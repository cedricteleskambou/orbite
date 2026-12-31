"""Omarchy services kept outside the portable rules engine."""

import hashlib
import json
import os
import re
import shutil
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
BRIDGE_TTL = 90
FOCUS_GRACE = 1.5

# Applications de bureau d'un réseau, comptées avec lui.
SOCIAL_APPS = {
    "discord": "discord.com",
    "vesktop": "discord.com",
    "legcord": "discord.com",
    "webcord": "discord.com",
    "freetube": "youtube.com",
}
# Fenêtre d'application web : le site figure dans sa classe.
WEB_APP = re.compile(r"[a-z]+-([a-z0-9.-]+\.[a-z]+)__")

SYSTEM_EXEMPT = {
    "xdg-desktop-portal-gtk",
    "xdg-desktop-portal-hyprland",
    "xdg-desktop-portal-kde",
    "org.freedesktop.impl.portal.desktop.gtk",
    "polkit-gnome-authentication-agent-1",
    "hyprpolkitagent",
    "walker",
    "wofi",
    "rofi",
}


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


def hypr_socket(name=".socket.sock"):
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if sig:
        cand = RUNTIME.parent / "hypr" / sig / name
        if cand.is_socket():
            return cand
    if "HYPRLAND_INSTANCE_SIGNATURE" in os.environ and not sig:
        return None
    base = RUNTIME.parent / "hypr"
    if not base.is_dir():
        return None
    found = []
    try:
        for entry in base.iterdir():
            cand = entry / name
            if cand.is_socket():
                try:
                    found.append((cand.stat().st_mtime, cand))
                except OSError:
                    pass
    except OSError:
        return None
    return max(found)[1] if found else None


def hypr_available():
    return bool(hypr_socket(".socket.sock"))


def wayland_display():
    val = os.environ.get("WAYLAND_DISPLAY")
    if val:
        return val
    if "WAYLAND_DISPLAY" in os.environ:
        return ""
    found = []
    try:
        for entry in RUNTIME.parent.iterdir():
            if re.fullmatch(r"wayland-\d+", entry.name) and entry.is_socket():
                try:
                    found.append((entry.stat().st_mtime, entry.name))
                except OSError:
                    pass
    except OSError:
        return ""
    return max(found)[1] if found else ""


def hypr(query):
    path = hypr_socket(".socket.sock")
    if not path:
        return {}
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(0.4)
            s.connect(str(path))
            s.sendall(("j/" + query).encode())
            data = s.makefile("rb").read(4194304)
            return json.loads(data) if data else {}
    except (ValueError, OSError):
        return {}


def command(*args, env=None):
    try:
        return subprocess.run(
            args, capture_output=True, timeout=2, text=True, check=True, env=env
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def omarchy_shell(*args):
    exe = shutil.which("omarchy-shell")
    if not exe and Path("/usr/share/omarchy/bin/omarchy-shell").is_file():
        exe = "/usr/share/omarchy/bin/omarchy-shell"
    if not exe:
        return ""
    env = os.environ.copy()
    if not env.get("OMARCHY_PATH") and Path("/usr/share/omarchy").is_dir():
        env["OMARCHY_PATH"] = "/usr/share/omarchy"
    wd = wayland_display()
    if wd:
        env["WAYLAND_DISPLAY"] = wd
    return command(exe, *args, env=env)


def dispatch(code):
    # Only constant Lua templates, validated addresses and numeric workspace IDs.
    path = hypr_socket(".socket.sock")
    if path:
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(0.4)
                s.connect(str(path))
                s.sendall(("eval hl.dispatch(hl.dsp." + code + ")").encode())
                return s.recv(4096).decode(errors="replace").strip()
        except OSError:
            pass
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
        ("ardia", "Ardia"),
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


def shown(raw):
    """Onglets de réseaux visibles ou audibles transmis par le module."""
    out = []
    for x in raw[:40] if isinstance(raw, list) else []:
        if isinstance(x, dict) and isinstance(x.get("host"), str) and len(x["host"]) < 254:
            title = x.get("title")
            out.append(
                dict(
                    host=x["host"],
                    title=title.strip()[:60] if isinstance(title, str) else "",
                    audible=x.get("audible") is True,
                    focused=x.get("focused") is True,
                )
            )
    return out


def is_self(w):
    # Main window, capture and smoke windows are never focus-blocked.
    name = w.get("class", "").lower()
    return (
        name == "orbite" or name == "io.github.orbite" or name.startswith("io.github.orbite.")
    )


def is_exempt(w):
    return is_self(w) or w.get("class", "").lower() in SYSTEM_EXEMPT


def launcher(mode="show"):
    env = os.environ.copy()
    wd = wayland_display()
    if wd:
        env["WAYLAND_DISPLAY"] = wd
    subprocess.Popen(
        [str(ROOT / "bin/orbite"), mode],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
    )


class Desktop:
    def __init__(self, engine):
        self.e = engine
        self.tabs = {}
        self.bridges = {}
        self.hidden_tabs = {}
        self.shown = {}
        self.active = {}
        self.last_raise = 0
        self.last_status = None
        self.idler = None
        self.idle = False
        self.warning = ""
        self.guard = None
        self.event_sock = None
        self._event_buf = b""
        self._last_probe = time.monotonic()
        self.last_win_key = ("", 0)
        self.last_win_at = 0.0
        self.ensure_idle()
        if os.environ.get("WAYLAND_DISPLAY") != "":
            self.connect_events()

    def ensure_idle(self):
        if self.idler and self.idler.poll() is None:
            return
        self.idler = None
        wd = wayland_display()
        if (ROOT / "build/orbite-idle").exists() and wd:
            env = os.environ.copy()
            env["WAYLAND_DISPLAY"] = wd
            try:
                self.idler = subprocess.Popen(
                    [str(ROOT / "build/orbite-idle")],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    env=env,
                )
                os.set_blocking(self.idler.stdout.fileno(), False)
            except OSError:
                self.idler = None

    def connect_events(self):
        if self.event_sock is not None:
            return
        path = hypr_socket(".socket2.sock")
        if not path:
            return
        try:
            s = socket.socket(socket.AF_UNIX)
            s.settimeout(0.3)
            s.connect(str(path))
            s.setblocking(False)
            self.event_sock = s
            self._event_buf = b""
        except OSError:
            self.event_sock = None

    def close_events(self):
        if self.event_sock is not None:
            try:
                self.event_sock.close()
            except OSError:
                pass
            self.event_sock = None
            self._event_buf = b""

    def drain_events(self):
        """Lit les événements Hyprland en attente ; renvoie True si la fenêtre active a changé."""
        if self.event_sock is None:
            return False
        changed = False
        try:
            chunk = self.event_sock.recv(8192)
            if not chunk:
                self.close_events()
                return False
            self._event_buf += chunk
            while b"\n" in self._event_buf:
                line, self._event_buf = self._event_buf.split(b"\n", 1)
                if line.startswith((b"activewindow>>", b"activewindowv2>>", b"focusedmon>>", b"workspace>>")):
                    changed = True
            if len(self._event_buf) > 32768:
                self._event_buf = b""
        except BlockingIOError:
            pass
        except OSError:
            self.close_events()
        return changed

    def connected_browsers(self):
        return sorted({v[3] for v in self.bridges.values()} | {v[5] for v in self.tabs.values()})

    def bridge_for(self, win, src):
        if not src:
            return None
        wpid = win.get("pid")
        cands = [v for v in self.bridges.values() if v[1] == src or (wpid and wpid in v[2])]
        exact = [v for v in cands if wpid and wpid in v[2]]
        return exact[0] if exact else (cands[0] if len(cands) == 1 and not cands[0][2] else None)

    def on_start(self):
        s = self.e.s
        if not self.e.live:
            return
        restore = s["pending_restore"]
        if (
            s["settings"]["quiet"]
            and omarchy_shell("notifications", "isDnd") == "off"
        ):
            restore["dnd"] = True
            self.e.save()
            omarchy_shell("notifications", "setDnd", "on")
        if not s["settings"]["workspace"] or self.e.live.get("mode") == "blacklist":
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
        allow_sites = self.e.session_allows_sites()
        windows = []
        for w in clients:
            origin = w.get("workspace", {}).get("id", -1)
            name = w.get("class", "").lower()
            is_bridged = allow_sites and bool(self.bridge_for(w, family(name)))
            if (
                origin > 0
                and address(w)
                and (is_self(w) or (name and name in self.e.live["resources"]) or is_bridged)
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
            dnd = omarchy_shell("notifications", "isDnd")
            if dnd == "on":
                dnd = omarchy_shell("notifications", "setDnd", "off")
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
        if p.get("disconnect"):
            proc_pids = set(pids(p))
            key = str(p.get("instance", ""))[:64]
            if key:
                self.bridges.pop(key, None)
                self.tabs.pop(key, None)
                self.hidden_tabs.pop(key, None)
                self.shown.pop(key, None)
            elif proc_pids:
                for store in (self.bridges, self.hidden_tabs):
                    for k in [k for k, v in store.items() if proc_pids.intersection(v[2])]:
                        store.pop(k, None)
                for k in [k for k, v in self.tabs.items() if proc_pids.intersection(v[3])]:
                    self.tabs.pop(k, None)
            return {}
        agent = p.get("browser")
        if agent not in ("Zen", "Firefox", "Brave", "Chromium", "Chrome", "Edge", "Vivaldi", "Ardia"):
            raise ValueError("Navigateur inconnu.")
        key = str(p.get("instance", ""))[:64]
        if not key:
            raise ValueError("Profil inconnu.")
        mono = time.monotonic()
        proc_pids = pids(p)
        label = self.profile(agent, key)
        self.bridges[key] = (mono, agent, proc_pids, label)
        windows = p.get("windows")
        windows = windows if type(windows) is int else 0
        self.shown[key] = (mono, proc_pids, shown(p.get("shown")), windows)
        if p.get("hello"):
            return {"policy": self.e.policy(label)}
        if p.get("hidden"):
            self.tabs.pop(key, None)
            self.hidden_tabs[key] = (mono, agent, proc_pids, label)
            return {"policy": self.e.policy(label)}
        self.hidden_tabs.pop(key, None)
        url = p.get("url", "")
        if not isinstance(url, str) or len(url) > 16384:
            raise ValueError("Adresse invalide.")
        host = hostname(url) if url.startswith(("http://", "https://")) else ""
        reason = self.e.blocked("site", url, label) if host else ""
        if reason and p.get("focused"):
            self.e.deny(host, reason)
        self.tabs[key] = (
            mono,
            agent,
            url if host and not reason else "",
            proc_pids,
            bool(p.get("focused")),
            label,
        )
        strict = bool(
            self.e.live
            and self.e.live.get("mode", "strict") == "strict"
            and host in ("youtube.com", "m.youtube.com", "youtu.be")
            and not reason
            and not self.e.browser_open(label)
            and not any(k in ("youtube.com", "youtu.be", "=youtube.com") for k in self.e.live["resources"])
        )
        return {"blocked": reason, "strict": strict, "policy": self.e.policy(label)}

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

    def witness(self):
        """Sites affichés ou audibles, pour la limite quotidienne tenue par le garde.

        blind : navigateurs visibles qui ne disent pas tout ce qu'ils montrent (fenêtre
        privée, module absent) ; le garde se fie alors à leur trafic."""
        mono = time.monotonic()
        self.shown = {k: v for k, v in self.shown.items() if mono - v[0] < 5}
        clients, monitors = hypr("clients"), hypr("monitors")
        clients = clients if isinstance(clients, list) else []
        # Un navigateur sans fenêtre, piloté par un script, ne montre rien à personne.
        drawn = {w.get("pid", 0) for w in clients}
        rows = [
            x
            for _, owners, items, _ in self.shown.values()
            if not clients or not owners or drawn.intersection(owners)
            for x in items
        ]
        hosts = {x["host"] for x in rows if x["audible"]}
        if self.idle:
            return dict(hosts=sorted(hosts), blind=[])
        hosts |= {x["host"] for x in rows if x["focused"]}
        spaces = {
            (m.get(k) or {}).get("id")
            for m in (monitors if isinstance(monitors, list) else [])
            for k in ("activeWorkspace", "specialWorkspace")
        }
        titles, count, visible = [], {}, set()
        for w in clients:
            name, pid = w.get("class", "").lower(), w.get("pid", 0)
            count[pid] = count.get(pid, 0) + 1
            if (w.get("workspace") or {}).get("id") not in spaces:
                continue
            if name in SOCIAL_APPS:
                hosts.add(SOCIAL_APPS[name])
            elif m := WEB_APP.match(name):
                hosts.add(m[1])
            if family(name):
                titles.append(w.get("title", ""))
                visible.add(pid)
        hosts |= {
            x["host"] for x in rows if x["title"] and any(t.startswith(x["title"]) for t in titles)
        }
        blind = set()
        for pid in visible:
            told = [n for _, owners, _, n in self.shown.values() if pid in owners]
            if not told or count[pid] > sum(told):
                blind.add(pid)
        win = hypr("activewindow")
        if isinstance(win, dict) and (src := family(win.get("class", ""))):
            if not any(
                v[4] and mono - v[0] < 4 and (v[1] == src or win.get("pid") in v[3])
                for v in self.tabs.values()
            ):
                blind.add(win.get("pid", 0))
        return dict(hosts=sorted(hosts)[:200], blind=sorted(blind))

    def protect(self):
        if time.monotonic() - self.last_raise < 0.6:
            return
        self.last_raise = time.monotonic()
        clients = hypr("clients")
        if isinstance(clients, list):
            # En session stricte, ramener directement sur une application de la tâche (ex. ChatGPT).
            if self.e.live and self.e.live.get("mode", "strict") == "strict":
                allowed = {r.casefold() for r in self.e.live["resources"]}
                for w in clients:
                    cls = w.get("class", "").lower()
                    if cls and cls in allowed and address(w):
                        dispatch('focus({window="address:' + address(w) + '"})')
                        return
            for w in clients:
                if is_self(w) and address(w):
                    dispatch('focus({window="address:' + address(w) + '"})')
                    return
        launcher()

    def tick(self, delta, observe=True):
        e = self.e
        s = e.s
        old = e.live
        e.tick()
        if not e.live and s["pending_restore"]:
            self.restore()
        if old and not e.live and s["session"]:
            launcher()
        mono = time.monotonic()
        if mono - self._last_probe >= 10:
            self._last_probe = mono
            self.ensure_idle()
            self.connect_events()
        if self.idler:
            try:
                v = self.idler.stdout.read()
                if v:
                    self.idle = v[-1:] == b"1"
            except OSError:
                pass
        self.tabs = {k: v for k, v in self.tabs.items() if mono - v[0] < 4}
        self.hidden_tabs = {k: v for k, v in self.hidden_tabs.items() if mono - v[0] < 4}
        self.bridges = {k: v for k, v in self.bridges.items() if mono - v[0] < BRIDGE_TTL}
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
        win_key = (name, win.get("pid", 0))
        if win_key != self.last_win_key:
            self.last_win_key = win_key
            self.last_win_at = mono
        if not name or is_exempt(win) or (self.idle and s["settings"]["idle"]):
            if not is_exempt(win) or is_self(win):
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
            wpid = win.get("pid")
            allow_sites = e.session_allows_sites() or e.browser_open(src)
            # Bloquer la navigation privée en session active ou quand des limites web existent.
            hidden_match = [
                v
                for v in self.hidden_tabs.values()
                if v[1] == src and (not v[2] or wpid in v[2])
            ]
            if hidden_match and (e.live or s["limits"]):
                e.deny("Navigation privée", "Bloqué par Orbite")
                self.protect()
                return
            candidates = [
                v
                for v in self.tabs.values()
                if v[4] and (v[1] == src or (wpid and wpid in v[3]))
            ]
            exact = [v for v in candidates if wpid and wpid in v[3]]
            selected = exact or (
                candidates if len(candidates) == 1 and not candidates[0][3] else []
            )
            if selected:
                _, _, target, _, _, src = max(selected)
                if not target:
                    if e.live and not allow_sites:
                        e.deny(name, "Hors de la tâche")
                        self.protect()
                    else:
                        e.last = None
                    return
                kind = "site"
            elif self.bridge_for(win, src):
                if e.live and not allow_sites:
                    e.deny(name, "Hors de la tâche")
                    self.protect()
                    return
                if mono - self.last_win_at < FOCUS_GRACE:
                    return
                if e.live and allow_sites:
                    e.last = None
                    return
        reason = e.blocked(kind, target, src or "Omarchy")
        if reason:
            e.deny(hostname(target) if kind == "site" else name, reason)
            self.protect()
            return
        if observe and 0 < delta < 3:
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
            left=round((r or {}).get("left", 0)) if (r and r["status"] == "paused") else 0,
            total=int((r or {}).get("minutes", 0)) * 60 if r else 0,
            mode=(r or {}).get("mode", "") if r else "",
            stopAt=(r or {}).get("stopAt", 0),
        )
        if out != self.last_status:
            tmp = RUNTIME / "status.tmp"
            tmp.write_text(json.dumps(out, ensure_ascii=False))
            tmp.replace(RUNTIME / "status.json")
            self.last_status = out
