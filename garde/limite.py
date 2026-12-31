"""Limite quotidienne d'Orbite : 15 minutes par réseau et par jour, sans réglage.

Le compte est tenu ici, avec les droits système. Orbite signale les réseaux affichés ; quand
il se tait ou qu'un navigateur n'a pas le module, le trafic de ce navigateur fait foi.
"""

import ctypes
import errno
import json
import os
import re
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

LIMIT = 15 * 60
CODES = 5  # saisies du mot de passe avant l'ouverture
GAP = 8 * 3600  # attente entre deux saisies
LATE = 24 * 3600  # au-delà, la série recommence
OPEN = 24 * 3600  # durée de l'ouverture
FRESH = 4  # âge maximal du signalement d'Orbite

# Le premier nom sert d'identifiant ; tous sont fermés à la fin du temps permis.
NETWORKS = {
    "youtube.com": (
        "YouTube",
        "youtu.be",
        "youtube-nocookie.com",
        "googlevideo.com",
        "youtubei.googleapis.com",
    ),
    "tiktok.com": ("TikTok", "tiktokv.com", "tiktokcdn.com"),
    "instagram.com": ("Instagram", "cdninstagram.com"),
    "snapchat.com": ("Snapchat",),
    "pinterest.com": ("Pinterest", "pinterest.fr", "pin.it"),
    "facebook.com": ("Facebook", "fb.com", "fb.watch"),
    "x.com": ("X", "twitter.com", "twimg.com"),
    "threads.net": ("Threads", "threads.com"),
    "bsky.app": ("Bluesky",),
    "reddit.com": ("Reddit", "redd.it"),
    "linkedin.com": ("LinkedIn", "licdn.com", "lnkd.in"),
    "discord.com": ("Discord", "discord.gg", "discordapp.com"),
}
# Outils de travail et connexion Google : jamais comptés, jamais fermés par la limite.
FREE = ("studio.youtube.com", "business.facebook.com", "accounts.youtube.com")
VIDEO = "googlevideo.com"
# Serveurs d'images et de vidéos : ils servent à compter le temps, pas à bloquer.
MEDIA = {
    "sc-cdn.net": "snapchat.com",
    "pinimg.com": "pinterest.com",
    "redditmedia.com": "reddit.com",
    "redditstatic.com": "reddit.com",
    "tiktokcdn-us.com": "tiktok.com",
    "tiktokcdn-eu.com": "tiktok.com",
    "ttwstatic.com": "tiktok.com",
    "discordapp.net": "discord.com",
    "bsky.network": "bsky.app",
    "fbcdn.net": "facebook.com",
}
GROUP = 77  # canal du noyau qui transmet les ouvertures de connexion
# Applications de bureau : Orbite voit leur fenêtre, le trafic ne sert que s'il se tait.
APPS = re.compile(r"discord|vesktop|legcord|webcord|freetube", re.I)
# Les outils en ligne de commande n'affichent rien : ils ne consomment pas le temps permis.
TOOLS = re.compile(
    r"^(python|yt-dlp|curl|wget|node|bun|deno|ruby|go$|git|claude|codex|ffmpeg|ssh|uv$|npm|gh$"
    r"|firecrawl|agent-reach|systemd|ss$)",
    re.I,
)


def covers(rule, name):
    return name == rule or name.endswith("." + rule)


def names(net):
    return (net, *NETWORKS[net][1:])


def network(host):
    """Réseau d'un nom de site, ou chaîne vide pour un site libre."""
    host = host.lower().rstrip(".")
    if any(covers(f, host) for f in FREE):
        return ""
    return next((n for n in NETWORKS if any(covers(d, host) for d in names(n))), "")


def carrier(host):
    """Réseau servi par une connexion, serveurs d'images et de vidéos compris."""
    if host.startswith("instagram.") and covers("fbcdn.net", host):
        return "instagram.com"
    return network(host) or next((n for d, n in MEDIA.items() if covers(d, host)), "")


def synced():
    """Vrai si l'heure vient d'un serveur de temps ; la régler à la main rend faux."""
    try:
        return ctypes.CDLL(None).adjtimex(ctypes.create_string_buffer(512)) in range(5)
    except (OSError, AttributeError):
        return False


class Daily:
    """Règles de la limite, sans aucun accès au système (testable seul)."""

    def __init__(self, path=None):
        self.path = path
        self.boot = None
        self.report = (-1e9, frozenset(), False, frozenset())
        self.s = dict(clock=0.0, days={}, codes=[], open=0.0)
        if path:
            try:
                saved = json.loads(path.read_text())
                for k, v in self.s.items():
                    kind = (int, float) if isinstance(v, float) else type(v)
                    if isinstance(saved.get(k), kind):
                        self.s[k] = saved[k]
            except (OSError, ValueError, AttributeError):
                pass

    def save(self):
        if not self.path:
            return
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.s))
        tmp.replace(self.path)

    def now(self, wall, boot, sure):
        """Heure de confiance : un changement d'heure à la main ne la déplace pas."""
        if sure or not self.s["clock"]:
            t = wall
        else:
            t = self.s["clock"] + (max(0, boot - self.boot) if self.boot is not None else 0)
        self.boot = boot
        self.s["clock"] = t
        return t

    @staticmethod
    def day(now):
        # Jour en temps universel, l'heure du Burkina : changer de fuseau ne donne rien.
        return time.strftime("%Y-%m-%d", time.gmtime(now))

    def used(self, now):
        return self.s["days"].get(self.day(now), {})

    def opened(self, now):
        return now < self.s["open"]

    def seen(self, p, mono):
        """Signalement d'Orbite : sites affichés ou audibles, et navigateurs sans témoin."""
        hosts = p.get("hosts")
        if not isinstance(hosts, list) or len(hosts) > 200:
            raise ValueError("Signalement invalide.")
        hosts = [h for h in hosts if isinstance(h, str) and len(h) < 254]
        nets = frozenset(filter(None, map(network, hosts)))
        studio = any(covers(FREE[0], h) for h in hosts)
        blind = p.get("blind")
        blind = frozenset(x for x in blind[:40] if type(x) is int) if isinstance(blind, list) else ()
        self.report = (mono, nets, studio, frozenset(blind))

    def add(self, traffic, seconds, now, mono):
        """Ajoute le temps écoulé à chaque réseau vu à l'écran ou dans le trafic."""
        at, nets, *_ = self.report
        active = set(traffic) | (nets if mono - at < FRESH else set())
        if not active or self.opened(now):
            return False
        days, today = self.s["days"], self.day(now)
        row = days.setdefault(today, {})
        for old in sorted(days)[:-8]:
            del days[old]
        before = self.blocked(now)
        for n in active:
            row[n] = round(min(LIMIT, row.get(n, 0) + max(0, min(seconds, 5))), 2)
        return self.blocked(now) != before

    def blocked(self, now):
        if self.opened(now):
            return ()
        return tuple(n for n, t in self.used(now).items() if n in NETWORKS and t >= LIMIT)

    def closed(self, now):
        """Noms de domaine à fermer."""
        return tuple(d for n in self.blocked(now) for d in names(n))

    def code(self, now):
        """Une saisie du mot de passe. La cinquième ouvre tout pendant OPEN secondes."""
        if self.opened(now):
            raise ValueError("Les limites sont déjà levées.")
        c = self.s["codes"]
        if c and now - c[-1] < GAP:
            raise ValueError("Trop tôt : huit heures séparent deux saisies.")
        if c and now - c[-1] > LATE:
            c.clear()
        c.append(now)
        if len(c) >= CODES:
            c.clear()
            self.s["open"] = now + OPEN
        self.save()

    def status(self, now):
        c = [] if self.s["codes"] and now - self.s["codes"][-1] > LATE else self.s["codes"]
        used = self.used(now)
        return dict(
            limit=LIMIT,
            nets=[
                dict(id=n, name=v[0], domains=names(n), used=round(used.get(n, 0)))
                for n, v in NETWORKS.items()
            ],
            blocked=self.blocked(now),
            free=FREE,
            codes=len(c),
            need=CODES,
            next=c[-1] + GAP if c else 0,
            late=c[-1] + LATE if c else 0,
            open=self.s["open"] if self.opened(now) else 0,
        )


def hello(packet):
    """(connexion, nom du site) lus dans l'ouverture d'une connexion chiffrée, sinon None."""
    try:
        if packet[0] >> 4 == 4:
            size, family, a, b = (packet[0] & 15) * 4, socket.AF_INET, packet[12:16], packet[16:20]
        else:
            size, family, a, b = 40, socket.AF_INET6, packet[8:24], packet[24:40]
        tcp = packet[size:]
        sport, dport = struct.unpack("!HH", tcp[:4])
        data = tcp[(tcp[12] >> 4) * 4 :]
        if data[0] != 22 or data[5] != 1:
            return None
        i = 43
        i += 1 + data[i]
        i += 2 + int.from_bytes(data[i : i + 2], "big")
        i += 1 + data[i]
        i += 2
        while i + 4 <= len(data):
            kind, length = struct.unpack("!HH", data[i : i + 4])
            if kind == 0:
                n = int.from_bytes(data[i + 7 : i + 9], "big")
                name = data[i + 9 : i + 9 + n].decode("ascii").lower()
                ends = socket.inet_ntop(family, a), socket.inet_ntop(family, b)
                return (ends[0], sport, ends[1], dport), name
            i += 4 + length
    except (IndexError, struct.error, ValueError):
        pass
    return None


def attribute(kind, data):
    return struct.pack("HH", 4 + len(data), kind) + data + b"\0" * (-len(data) % 4)


def packets(data):
    """Paquets contenus dans un message du canal NFLOG."""
    out = []
    while len(data) >= 20:
        size, kind = struct.unpack("IH", data[:6])
        if size < 20:
            break
        body = data[20:size]
        while kind == 0x400 and len(body) >= 4:
            length, name = struct.unpack("HH", body[:4])
            if length < 4:
                break
            if name & 0x7FFF == 9:
                out.append(body[4:length])
            body = body[(length + 3) & ~3 :]
        data = data[(size + 3) & ~3 :]
    return out


def listen():
    """Reçoit les ouvertures de connexion que le pare-feu copie, entières, avant découpage."""
    s = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 12)  # NETLINK_NETFILTER
    s.settimeout(3)
    s.bind((0, 0))
    for option in (
        attribute(1, b"\1"),  # s'abonner
        attribute(2, struct.pack("!IBB", 0xFFFF, 2, 0)) + attribute(5, struct.pack("!I", 1)),
    ):
        body = struct.pack("!BBH", 0, 0, GROUP) + option
        s.send(struct.pack("IHHII", 16 + len(body), 0x401, 5, 1, 0) + body)
        reply = s.recv(8192)
        if struct.unpack("H", reply[4:6])[0] == 2 and struct.unpack("i", reply[16:20])[0]:
            raise OSError(-struct.unpack("i", reply[16:20])[0], "canal NFLOG refusé")
    s.settimeout(None)
    return s


def endpoint(text):
    host, _, port = text.rpartition(":")
    host = host.strip("[]").partition("%")[0]
    return host.removeprefix("::ffff:"), int(port)


def proc(pid):
    """(nom, parent, ligne de commande) d'un programme."""
    try:
        path = Path(f"/proc/{pid}")
        head, _, tail = (path / "stat").read_text().rpartition(")")
        line = (path / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        return head.partition("(")[2], int(tail.split()[1]), line
    except (OSError, ValueError, IndexError):
        return "", 0, ""


class Traffic:
    """Trafic des réseaux par programme, sans lire aucun contenu."""

    def __init__(self, browser):
        self.browser = browser  # reconnaît un navigateur à son nom
        self.flows = {}  # connexion -> [réseau, vidéo, octets reçus, instant]
        self.hits = {}
        self.heat = {}
        self.at = 0.0
        self.lock = threading.Lock()

    def start(self):
        def loop():
            s = None
            while True:
                try:
                    s = s or listen()
                    for p in packets(s.recv(262144)):
                        self.note(hello(p))
                except OSError as ex:
                    # Le blocage continue sans ce témoin, qui est relancé.
                    if ex.errno != errno.ENOBUFS:
                        print("témoin du trafic indisponible :", ex, flush=True)
                        s = None
                        time.sleep(10)

        threading.Thread(target=loop, daemon=True).start()

    def note(self, found):
        if found and (net := carrier(found[1])):
            with self.lock:
                self.flows[found[0]] = [net, covers(VIDEO, found[1]), 0, time.monotonic()]

    def witnessed(self):
        """Navigateurs reliés à Orbite par le module, donc déjà comptés par onglet."""
        roots = set()
        for path in Path("/proc").glob("[0-9]*"):
            _, parent, line = proc(int(path.name))
            if not re.search(r"\borbite(-native)? native\b", line):
                continue
            for _ in range(7):
                name, above, _ = proc(parent)
                if self.browser(name):
                    roots.add(parent)
                if above < 2:
                    break
                parent = above
        return roots

    def kind(self, name, pid):
        """« web », « app » ou rien : seul un programme à fenêtre consomme le temps permis."""
        if APPS.search(name):
            return "app"
        if not self.browser(name):
            # Un navigateur rangé hors du système porte un nom inconnu.
            if TOOLS.match(name):
                return ""
            try:
                exe = os.readlink(f"/proc/{pid}/exe")
            except OSError:
                return ""
            if exe.startswith(("/usr/", "/opt/")):
                return ""
        for _ in range(6):  # un navigateur sans fenêtre sert un script
            _, above, line = proc(pid)
            if re.search(r"(^| )--?headless", line):
                return ""
            if above < 2:
                break
            pid = above
        return "web"

    def poll(self, mono, fresh, studio, blind):
        """Réseaux actifs. fresh : Orbite répond ; blind : navigateurs qu'il ne voit pas."""
        with self.lock:
            flows = dict(self.flows)
        if flows and mono - self.at >= 3:
            self.at = mono
            for net in self.measure(flows, mono, fresh, studio, blind):
                # Deux échanges rapprochés : un simple bouton de partage ne compte pas.
                self.hits[net] = [t for t in self.hits.get(net, []) if mono - t < 30] + [mono]
                if len(self.hits[net]) > 1:
                    self.heat[net] = mono + 40
        self.heat = {n: t for n, t in self.heat.items() if t > mono}
        return set(self.heat)

    def measure(self, flows, mono, fresh, studio, blind):
        try:
            out = subprocess.run(
                ["ss", "-tnpiOH", "state", "established"],
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return set()
        found, alive, roots = set(), set(), None
        for line in out.splitlines():
            part = line.split(None, 4)
            try:
                key = (*endpoint(part[2]), *endpoint(part[3]))
            except (IndexError, ValueError):
                continue
            flow = flows.get(key)
            if not flow:
                continue
            alive.add(key)
            got = int(m[1]) if (m := re.search(r"bytes_received:(\d+)", line)) else 0
            delta, flow[2] = got - flow[2], got
            if delta < 5000 or flow[0] in found:
                continue
            owners = [(n, int(p)) for n, p in re.findall(r'\("([^"]+)",pid=(\d+)', line)]
            kinds = {self.kind(n, p) for n, p in owners}
            if "web" in kinds:
                if fresh and flow[1] and not studio and delta >= 100_000:
                    found.add(flow[0])  # vidéo affichée par un autre site
                    continue
                if fresh:
                    roots = self.witnessed() if roots is None else roots
                    if all(self.under(p, roots) and not self.under(p, blind) for _, p in owners):
                        continue
                found.add(flow[0])
            elif "app" in kinds and not fresh:
                found.add(flow[0])
        with self.lock:
            for key, flow in flows.items():
                if key not in alive and mono - flow[3] > 10:
                    self.flows.pop(key, None)
        return found

    @staticmethod
    def under(pid, roots):
        for _ in range(12):
            if pid in roots:
                return True
            pid = proc(pid)[1]
            if pid < 2:
                return False
        return False
