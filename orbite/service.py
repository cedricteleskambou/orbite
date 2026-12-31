"""Single writer per user, private socket. No HTTP listener."""

import fcntl
import json
import os
import select
import signal
import socket
import struct
import subprocess
import sys
import time
import traceback
from pathlib import Path

from . import lock as system_lock
from .core import Engine, clean, day, number
from .desktop import DATA, RUNTIME, SOCK, Desktop, hypr, hypr_available, is_self, setup, theme

CODE = "/usr/local/lib/orbite/code"


def request(action, p=None):
    with socket.socket(socket.AF_UNIX) as c:
        c.settimeout(12)
        c.connect(str(SOCK))
        c.sendall(json.dumps([action, p or {}]).encode() + b"\n")
        msg = json.loads(c.makefile("rb").readline())
        if "error" in msg:
            raise ValueError(msg["error"])
        return msg["ok"]


def handle(d, action, p):
    e = d.e
    if action == "tab":
        return d.browser(p)
    if action == "state":
        days = number(p.get("days", 1), 1, 31)
        offset = number(p.get("offset", 0), 0, 365)
        return {
            **e.s,
            "today": day(),
            "theme": theme(),
            "stats": e.stats(days, offset),
            "browsers": d.connected_browsers(),
            "idleAvailable": bool(d.idler and d.idler.poll() is None),
            "warning": d.warning,
            "guard": bool(d.guard and d.guard.ok),
            "daily": e.daily,
            "hypr": hypr_available(),
        }
    if action == "apps":
        return sorted(
            {w["class"].lower() for w in hypr("clients") if w.get("class") and not is_self(w)}
        )
    if action == "feedback":
        text = clean(p["text"], 400)
        # Private file by default; the comment never appears in process arguments.
        path = DATA / "feedback.txt"
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
            os.write(fd, (text + "\n").encode())
        finally:
            os.close(fd)
        if os.environ.get("ORBITE_RETOUR") == "1":
            try:
                subprocess.run(
                    ["retour", "add", "orbite", str(path)],
                    timeout=3,
                    check=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except (OSError, subprocess.SubprocessError):
                pass
        return True
    if action == "unlockCode":
        # Le gestionnaire de services ouvre la fenêtre du mot de passe : ce service n'a pas
        # le droit de gagner des privilèges. Le garde compte ensuite la saisie.
        if not Path(CODE).is_file():
            raise ValueError("Le garde de l’ordinateur n’est pas installé.")
        subprocess.run(
            ["systemd-run", "--user", "--collect", "--quiet", "--", "pkexec", CODE],
            timeout=5,
            check=True,
            stdin=subprocess.DEVNULL,
        )
        return True
    if action == "status":
        return dict(session=e.s["session"], tracking=e.s["settings"]["tracking"])
    if action == "limit" and p.get("kind") != "hold" and not e.s["settings"]["tracking"]:
        raise ValueError("Activer le suivi avant de fixer une limite quotidienne.")
    if action in ("removeLimit", "limit", "settings", "socialHold") and e.live:
        raise ValueError("Réglages figés pendant la session.")
    pending = e.live
    answer = e.apply(action, p)
    if action in ("start", "quickStart"):
        d.on_start()
    if pending and not e.live:
        d.restore()
    return answer


def serve():
    setup()
    lock = (RUNTIME / "daemon.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    e = Engine(DATA / "history.sqlite3")
    d = Desktop(e)
    d.guard = system_lock.Guard(e)
    if not e.live:
        d.restore()
    stop = False

    def quit(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, quit)
    signal.signal(signal.SIGINT, quit)
    with socket.socket(socket.AF_UNIX) as srv:
        # Listen before publishing the path so clients never hit a bound but deaf socket.
        tmp = RUNTIME / "control.tmp"
        tmp.unlink(missing_ok=True)
        srv.bind(str(tmp))
        srv.listen(16)
        srv.setblocking(False)
        tmp.replace(SOCK)
        previous = flush = time.monotonic()
        try:
            while not stop:
                now = time.monotonic()
                if now - previous >= 1:
                    # A desktop fault must not take the control socket down.
                    try:
                        d.tick(now - previous, observe=True)
                        d.guard.sync()
                    except Exception:
                        traceback.print_exc()
                    try:
                        d.guard.watch(d)
                    except Exception:
                        traceback.print_exc()
                    previous = now
                if now - flush > 5:
                    if e.dirty:
                        e.save()
                    flush = now
                timeout = max(0.01, 1 - (time.monotonic() - previous))
                readers = [srv] + ([d.event_sock] if d.event_sock is not None else [])
                try:
                    ready, _, _ = select.select(readers, [], [], timeout)
                except (OSError, ValueError):
                    d.close_events()
                    continue
                if d.event_sock is not None and d.event_sock in ready:
                    if d.drain_events():
                        try:
                            d.tick(0, observe=False)
                        except Exception:
                            traceback.print_exc()
                if srv not in ready:
                    continue
                try:
                    c, _ = srv.accept()
                except OSError:
                    continue
                with c:
                    c.settimeout(1)
                    try:
                        a, p = json.loads(c.makefile("rb").readline(131072))
                        if not isinstance(a, str) or not isinstance(p, dict):
                            raise ValueError("Requête invalide.")
                        msg = {"ok": handle(d, a, p)}
                        d.guard.sync(a in ("stop", "keepGoing", "start", "quickStart"))
                    except (ValueError, KeyError, TypeError, TimeoutError) as ex:
                        msg = {"error": str(ex)}
                    except Exception:
                        traceback.print_exc()
                        msg = {"error": "Erreur interne. Vérifier le journal du service."}
                    try:
                        c.sendall(json.dumps(msg).encode() + b"\n")
                    except OSError:
                        pass
        finally:
            d.close_events()
            if d.idler and d.idler.poll() is None:
                d.idler.terminate()
            if not e.live:
                d.restore()
            e.save()
            e.db.close()
            SOCK.unlink(missing_ok=True)
            (RUNTIME / "status.json").unlink(missing_ok=True)


def native():
    # Restrict the extension to site checks. Do not proxy arbitrary commands.
    pid = os.getppid()
    candidates = []
    zen = ardia = False
    for _ in range(7):
        try:
            path = Path(f"/proc/{pid}")
            name = (path / "comm").read_text().strip().lower()
            if not zen:
                try:
                    exe = os.path.basename(os.readlink(path / "exe")).lower()
                except OSError:
                    exe = ""
                zen = name in ("zen", "zen-bin") or exe in ("zen", "zen-bin")
                ardia = ardia or "ardia" in (name, exe)
            if any(
                x in name
                for x in ("chrome", "chromium", "zen", "firefox", "brave", "vivaldi", "msedge", "ardia")
            ):
                candidates.append(pid)
            pid = int((path / "status").read_text().split("PPid:")[1].split()[0])
            if pid < 2:
                break
        except (OSError, ValueError, IndexError):
            break
    inp = sys.stdin.buffer
    last_instance = ""
    try:
        while header := inp.read(4):
            if len(header) != 4:
                break
            size = struct.unpack("=I", header)[0]
            if size > 65536:
                break
            try:
                raw = json.loads(inp.read(size))
            except ValueError:
                raw = None
            # Forward only the fields the service needs; nothing else leaves this process.
            data = (
                {
                    k: raw[k]
                    for k in ("browser", "instance", "url", "focused", "hidden", "hello", "shown", "windows")
                    if k in raw
                }
                if isinstance(raw, dict)
                else {}
            )
            if data.get("instance"):
                last_instance = str(data["instance"])[:64]
            if zen and data.get("browser") == "Firefox":
                data["browser"] = "Zen"
            if ardia:
                data["browser"] = "Ardia"
            # Toute la chaîne : la fenêtre Hyprland peut appartenir à une enveloppe ou à l'enfant.
            data["pids"] = candidates
            try:
                out = request("tab", data) if raw is not None else {"error": "invalid"}
            except (OSError, ValueError):
                out = {"offline": True}
            payload = json.dumps(out).encode()
            sys.stdout.buffer.write(struct.pack("=I", len(payload)) + payload)
            sys.stdout.buffer.flush()
    finally:
        try:
            request("tab", {"disconnect": True, "instance": last_instance, "pids": candidates})
        except (OSError, ValueError):
            pass
