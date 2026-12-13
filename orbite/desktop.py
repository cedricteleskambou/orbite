"""Omarchy services kept outside the portable rules engine."""

import hashlib
import json
import os
import re
import socket
import subprocess
import time
import tomllib
from pathlib import Path

from .core import day, hostname

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "orbite"
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR", DATA)) / "orbite"
SOCK = RUNTIME / "control"
SCHEME = Path.home() / ".local/state/omarchy/current/theme/colors.toml"
RESTORE_TRIES = 3
RESTORE_DELAY = 5


def setup():
    os.umask(0o077)
    for path in (DATA, RUNTIME):
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.is_symlink() or path.stat().st_uid != os.getuid():
            raise RuntimeError("Dossier non privé")
        path.chmod(0o700)


def theme():
    try:
        with SCHEME.open("rb") as f:
            return {
                k: v
                for k, v in tomllib.load(f).items()
                if isinstance(v, str) and re.fullmatch(r"#[a-fA-F0-9]{6}|light|dark", v)
            }
    except (OSError, ValueError):
        return {}


def pids(p):
    """Chaîne de processus navigateur transmise par le pont natif (enveloppes comprises)."""
    raw = p.get("pids")
    raw = raw if isinstance(raw, list) else [p.get("pid", 0)]
    return tuple(x for x in raw[:8] if isinstance(x, int) and not isinstance(x, bool) and x > 1)


def hypr(query):
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return {}
    path = RUNTIME.parent / "hypr" / os.environ["HYPRLAND_INSTANCE_SIGNATURE"] / ".socket.sock"
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(0.4)
            s.connect(str(path))
            s.sendall(("j/" + query).encode())
            data = s.makefile("rb").read(4194304)
            return json.loads(data) if data else {}
    except (ValueError, OSError):
        return {}


def command(*args):
    try:
        return subprocess.run(
            args, capture_output=True, timeout=2, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def dispatch(code):
    # Only constant Lua templates, validated addresses and numeric workspace IDs.
    return command("hyprctl", "eval", "hl.dispatch(hl.dsp." + code + ")")


def address(w):
    a = w.get("address", "")
    return a if re.fullmatch(r"0x[\da-fA-F]+", a) else ""


def move(a, ws):
    if re.fullmatch(r"0x[\da-fA-F]+", a) and isinstance(ws, int) and ws > 0:
        dispatch(f'window.move({{workspace="{ws}",follow=false,window="address:{a}"}})')


def family(name):
    text = name.lower()
    if text.startswith("chrome-") and "__" in text:
        return "Chromium"
    for key, label in [
        ("zen", "Zen"),
        ("firefox", "Firefox"),
        ("brave", "Brave"),
        ("chromium", "Chromium"),
        ("google-chrome", "Chrome"),
        ("chrome", "Chrome"),
        ("vivaldi", "Vivaldi"),
        ("microsoft-edge", "Edge"),
    ]:
        if text == key or text.startswith(key + "-") or text.endswith("." + key):
            return label
    return ""


def is_self(w):
    # Main window, capture and smoke windows are never focus-blocked.
    name = w.get("class", "").lower()
    return (
        name == "orbite" or name == "io.github.orbite" or name.startswith("io.github.orbite.")
    )


def launcher(mode="show"):
    subprocess.Popen(
        [str(ROOT / "bin/orbite"), mode],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


class Desktop:
    def __init__(self, engine):
        self.e = engine
        self.tabs = {}
        self.active = {}
        self.last_raise = 0
        self.last_status = None
        self.idler = None
        self.idle = False
        self.warning = ""
        if (ROOT / "build/orbite-idle").exists() and os.getenv("WAYLAND_DISPLAY"):
            self.idler = subprocess.Popen(
                [str(ROOT / "build/orbite-idle")], stdout=subprocess.PIPE
            )
            os.set_blocking(self.idler.stdout.fileno(), False)

    def on_start(self):
        s = self.e.s
        if not self.e.live:
            return
        restore = s["pending_restore"]
        if (
            s["settings"]["quiet"]
            and command("omarchy-shell", "notifications", "isDnd") == "off"
        ):
            restore["dnd"] = True
            self.e.save()
            command("omarchy-shell", "notifications", "setDnd", "on")
        if not s["settings"]["workspace"]:
            return
        current = hypr("activeworkspace").get("id")
        clients = hypr("clients")
        if not current or current < 1 or not clients:
            return
        used = {w["id"] for w in hypr("workspaces")}
        dest = next((i for i in range(9, 0, -1) if i not in used), None)
        if not dest:
            self.warning = "Aucun bureau libre. Fenêtres laissées en place."
            return
        windows = []
        for w in clients:
            origin = w.get("workspace", {}).get("id", -1)
            name = w.get("class", "").lower()
            if (
                origin > 0
                and address(w)
                and (is_self(w) or (name and name in self.e.live["resources"]))
            ):
                windows.append([address(w), origin, w.get("pid")])
        if windows:
            restore.update(before=current, dest=dest, windows=windows)
            self.e.save()
            for a, _, _ in windows:
                move(a, dest)
            dispatch(f'focus({{workspace="{dest}"}})')

    def restore(self):
        info = self.e.s["pending_restore"]
        if not info:
            return
        if info.get("dnd"):
            dnd = command("omarchy-shell", "notifications", "isDnd")
            if dnd == "on":
                dnd = command("omarchy-shell", "notifications", "setDnd", "off")
            if dnd == "off":
                info.pop("dnd")
        pending = info.get("windows")
        if pending and time.time() >= info.get("retry_at", 0):

            def parked(clients):
                return {
                    (address(w), w.get("pid"))
                    for w in clients
                    if w.get("workspace", {}).get("id") == info["dest"]
                }

            clients = hypr("clients")
            left = None
            if isinstance(clients, list):
                for a, ws, pid in pending:
                    if (a, pid) in parked(clients):
                        move(a, ws)
                after = hypr("clients")
                if isinstance(after, list):
                    gone = parked(after)
                    left = [x for x in pending if (x[0], x[2]) in gone]
            if left is None:
                left = pending
            if left:
                info["windows"] = left
                info["tries"] = info.get("tries", 0) + 1
                if info["tries"] >= RESTORE_TRIES:
                    self.warning = "Certaines fenêtres sont restées sur le bureau de session."
                    left = []
                else:
                    info["retry_at"] = time.time() + RESTORE_DELAY * info["tries"]
            if not left:
                if isinstance(clients, list):
                    dispatch(f'focus({{workspace="{int(info["before"])}"}})')
                for k in ("windows", "before", "dest", "tries", "retry_at"):
                    info.pop(k, None)
        self.e.save()

    def browser(self, p):
        agent = p.get("browser")
        if agent not in ("Zen", "Firefox", "Brave", "Chromium", "Chrome", "Edge", "Vivaldi"):
            raise ValueError("Navigateur inconnu.")
        key = str(p.get("instance", ""))[:64]
        if not key:
            raise ValueError("Profil inconnu.")
        if p.get("hidden"):
            self.tabs.pop(key, None)
            return {}
        url = p.get("url", "")
        if not isinstance(url, str) or len(url) > 16384:
            raise ValueError("Adresse invalide.")
        host = hostname(url) if url.startswith(("http://", "https://")) else ""
        label = self.profile(agent, key)
        reason = self.e.blocked("site", url, label) if host else ""
        if reason and p.get("focused"):
            self.e.deny(host, reason)
        self.tabs[key] = (
            time.monotonic(),
            agent,
            url if host and not reason else "",
            pids(p),
            bool(p.get("focused")),
            label,
        )
        strict = bool(
            self.e.live
            and host in ("youtube.com", "m.youtube.com", "youtu.be")
            and not reason
            and not any(k in ("youtube.com", "youtu.be") for k in self.e.live["resources"])
        )
        return {"blocked": reason, "strict": strict}

    def profile(self, agent, key):
        """Libellé stable par profil : « Zen » pour le premier, « Zen 2 » ensuite.
        Seule une empreinte courte de l'identifiant aléatoire de l'extension est gardée."""
        seen = self.e.s.setdefault("browser_profiles", {})
        tag = hashlib.sha256(key.encode()).hexdigest()[:12]
        known = seen.setdefault(agent, [])
        if tag not in known:
            if len(known) >= 8:
                return agent + " +"
            known.append(tag)
            self.e.dirty = True
        n = known.index(tag)
        return agent if n == 0 else f"{agent} {n + 1}"

    def protect(self):
        if time.monotonic() - self.last_raise < 2:
            return
        self.last_raise = time.monotonic()
        for w in hypr("clients"):
            if is_self(w) and address(w):
                dispatch('focus({window="address:' + address(w) + '"})')
                return
        launcher()

    def tick(self, delta):
        e = self.e
        s = e.s
        old = e.live
        e.tick()
        if not e.live and s["pending_restore"]:
            self.restore()
        if old and not e.live:
            launcher()
        if self.idler:
            v = self.idler.stdout.read()
            if v:
                self.idle = v[-1:] == b"1"
        mono = time.monotonic()
        self.tabs = {k: v for k, v in self.tabs.items() if mono - v[0] < 4}
        if (
            s["settings"]["morning"]
            and s["morning_day"] != day()
            and not s["session"]
            and 5 <= time.localtime().tm_hour < 16
            and not self.idle
        ):
            s["morning_day"] = day()
            e.save()
            launcher()
        self.status()
        if not (s["settings"]["tracking"] or e.live or s["limits"]):
            return
        win = hypr("activewindow")
        name = win.get("class", "").lower()
        if not name or is_self(win) or (self.idle and s["settings"]["idle"]):
            e.last = None
            return
        src = family(name)
        kind = "app"
        target = name
        # An explicit limit on the browser app wins over any allowed site; nothing is counted.
        reason = e.blocked("app", name, session=False) if src else ""
        if reason:
            e.deny(name, reason)
            self.protect()
            return
        if src:
            candidates = [
                v
                for v in self.tabs.values()
                if v[4] and (v[1] == src or win.get("pid") in v[3])
            ]
            exact = [v for v in candidates if win.get("pid") in v[3]]
            selected = exact or (
                candidates if len(candidates) == 1 and not candidates[0][3] else []
            )
            if selected:
                _, _, target, _, _, src = max(selected)
                if not target:
                    e.last = None
                    return
                kind = "site"
        reason = e.blocked(kind, target, src or "Omarchy")
        if reason:
            e.deny(hostname(target) if kind == "site" else name, reason)
            self.protect()
            return
        if 0 < delta < 3:
            e.observe(kind, target, src or "Omarchy", delta)

    def status(self):
        r = self.e.live
        task = r or next(
            (
                t
                for t in self.e.s["tasks"]
                if t["priority"] and t["day"] == day() and not t["done"]
            ),
            {},
        )
        out = dict(
            title=task.get("title", ""),
            until=(r or {}).get("until", 0),
            paused=bool(r and r["status"] == "paused"),
        )
        if out != self.last_status:
            tmp = RUNTIME / "status.tmp"
            tmp.write_text(json.dumps(out, ensure_ascii=False))
            tmp.replace(RUNTIME / "status.json")
            self.last_status = out
