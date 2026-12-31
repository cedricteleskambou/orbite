#!/usr/bin/python3 -I
"""Garde d'Orbite : applique le blocage à tout l'ordinateur, avec les droits système.

Le service utilisateur demande un verrou ; le garde le tient seul jusqu'à son terme.
Un verrou de session ne peut que s'allonger ou s'étendre. Sa levée anticipée attend WAIT.
Deux couches : noms de domaine (systemd-resolved) et pare-feu (nom du site dans la connexion).
"""

import json
import os
import re
import selectors
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import limite  # noqa: E402

UID = int(os.environ.get("ORBITE_UID", "1000"))
STATE = Path("/var/lib/orbite-garde/state.json")
DAILY = Path("/var/lib/orbite-garde/limite.json")
SOCK = Path("/run/orbite-garde/control")
DELEGATES = Path("/run/systemd/dns-delegate.d")
SINK = "127.0.77.1"
WAIT = 600
MAX_LOCK = 8 * 3600 + 600
MAX_SOFT = 24 * 3600 + 60
CHAIN = "ORBITE"
CHAIN_OUT = "ORBITE_SORTIE"
RESOLVER = "systemd-resolve"

# Résolveurs chiffrés connus : ils contourneraient le résolveur du système.
# Le dernier nom demande aux navigateurs Mozilla de garder le résolveur du système.
DOH_HOSTS = (
    "cloudflare-dns.com",
    "one.one.one.one",
    "dns.google",
    "dns.google.com",
    "dns.quad9.net",
    "doh.opendns.com",
    "dns.nextdns.io",
    "dns.adguard-dns.com",
    "dns.adguard.com",
    "doh.cleanbrowsing.org",
    "dns.mullvad.net",
    "dns.controld.com",
    "use-application-dns.net",
)
DOH_V4 = (
    "1.1.1.1,1.0.0.1,1.1.1.2,1.0.0.2,1.1.1.3,1.0.0.3,8.8.8.8,8.8.4.4,"
    "9.9.9.9,149.112.112.112,208.67.222.222,208.67.220.220,94.140.14.14,94.140.15.15"
)
DOH_V6 = (
    "2606:4700:4700::1111,2606:4700:4700::1001,2606:4700:4700::1112,"
    "2606:4700:4700::1002,2001:4860:4860::8888,2001:4860:4860::8844,2620:fe::fe,2620:fe::9"
)
# La connexion à un compte Google passe par ce nom.
ALWAYS_ALLOW = ("accounts.youtube.com",)
# Plages partagées : les connexions déjà ouvertes y sont coupées une fois, puis se rétablissent.
SHARED_NETS = {
    "youtube.com": (
        "64.233.160.0/19 74.125.0.0/16 108.177.0.0/17 142.250.0.0/15 172.217.0.0/16 "
        "172.253.0.0/16 173.194.0.0/16 209.85.128.0/17 216.58.192.0/19 216.239.32.0/19 "
        "[2607:f8b0::]/32 [2a00:1450::]/32"
    ).split(),
    "facebook.com": (
        "31.13.24.0/21 31.13.64.0/18 57.144.0.0/14 157.240.0.0/16 163.70.128.0/17 "
        "[2a03:2880::]/32"
    ).split(),
}
BROWSERS = re.compile(
    r"zen|firefox|librewolf|waterfox|chrom|brave|vivaldi|msedge|opera|ardia|qutebrowser"
    r"|epiphany|WebKit|falkon|\btor\b",
    re.I,
)
DOMAIN = re.compile(r"(?=.{4,100}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]+")


def log(*parts):
    print(*parts, flush=True)


def run(*args, data=None, timeout=10):
    try:
        p = subprocess.run(
            args, input=data, text=True, capture_output=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.SubprocessError) as ex:
        log("échec", args[0], ex)
        return False, ""
    return p.returncode == 0, p.stdout if p.returncode == 0 else p.stderr


def covers(rule, name):
    return name == rule or name.endswith("." + rule)


def domains(values):
    if not isinstance(values, list) or len(values) > 200:
        raise ValueError("Liste de domaines invalide.")
    out = []
    for v in values:
        if not isinstance(v, str) or not DOMAIN.fullmatch(v):
            raise ValueError("Domaine invalide.")
        if v not in out:
            out.append(v)
    return out


def stamp(v, now, cap):
    if type(v) not in (int, float) or v != v:
        raise ValueError("Échéance invalide.")
    return min(float(v), now + cap)


class Lock:
    """Règles du verrou, sans aucun accès au système (testable seul)."""

    def __init__(self, path=None):
        self.path = path
        self.s = dict(until=0, domains=[], allow=[], release=0, soft={}, soft_allow=[])
        if path:
            try:
                saved = json.loads(path.read_text())
                self.s.update({k: saved[k] for k in self.s if k in saved})
            except (OSError, ValueError, AttributeError):
                pass

    def save(self):
        if not self.path:
            return
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.s))
        tmp.replace(self.path)

    def active(self, now):
        end = self.s["until"]
        if self.s["release"]:
            end = min(end, self.s["release"])
        return now < end

    def expire(self, now):
        before = json.dumps(self.s)
        if self.s["until"] and not self.active(now):
            self.s.update(until=0, domains=[], allow=[], release=0)
        self.s["soft"] = {d: t for d, t in self.s["soft"].items() if t > now}
        if json.dumps(self.s) != before:
            self.save()

    def apply(self, op, p, now):
        self.expire(now)
        s = self.s
        before = json.dumps(s)
        if op == "lock":
            names, allow = domains(p.get("domains")), domains(p.get("allow", []))
            until = stamp(p.get("until"), now, MAX_LOCK)
            if self.active(now):
                s["until"] = max(s["until"], until)
                s["domains"] += [d for d in names if d not in s["domains"]]
                s["allow"] = [a for a in s["allow"] if a in allow]
            elif until > now and names:
                s.update(until=until, domains=names, allow=allow, release=0)
        elif op == "release":
            if self.active(now) and not s["release"]:
                s["release"] = now + WAIT
        elif op == "keep":
            s["release"] = 0
        elif op == "soft":
            rules = p.get("rules")
            if not isinstance(rules, dict):
                raise ValueError("Règles invalides.")
            names = domains(list(rules))
            s["soft"] = {d: stamp(rules[d], now, MAX_SOFT) for d in names}
            s["soft_allow"] = domains(p.get("allow", []))
            self.expire(now)
        elif op != "status":
            raise ValueError("Action inconnue.")
        if json.dumps(s) != before:
            self.save()
        return dict(
            active=self.active(now), until=s["until"], release=s["release"], soft=len(s["soft"])
        )

    def effective(self, now, daily=()):
        """(bloqués, exceptions) : une exception vaut si aucune règle active ne la contredit.

        daily : domaines dont le temps du jour est épuisé."""
        self.expire(now)
        s = self.s
        hard = s["domains"] if self.active(now) else []
        soft = list(s["soft"])
        blocked = tuple(sorted(set(hard) | set(soft) | set(daily)))
        if not blocked:
            return (), ()
        allow = set(ALWAYS_ALLOW)
        for a in set(s["allow"]) | set(s["soft_allow"]) | set(limite.FREE if daily else ()):
            if any(covers(d, a) for d in hard) and a not in s["allow"]:
                continue
            if any(covers(d, a) for d in soft) and a not in s["soft_allow"]:
                continue
            if any(covers(d, a) for d in daily) and a not in limite.FREE:
                continue
            allow.add(a)
        # Une exception égale à un domaine bloqué, ou plus large, n'a pas de sens ici.
        allow = {a for a in allow if any(covers(d, a) and d != a for d in blocked)}
        return blocked, tuple(sorted(allow))


def sni(name):
    """Nom exact dans l'ouverture d'une connexion chiffrée : type, longueur, nom."""
    return f"|0000{len(name):02x}|{name}"


def firewall(blocked, allow, v6=False):
    """Texte iptables-restore. Seuls les petits paquets sont lus, pas les envois volumineux."""
    look = "-p tcp -m length --length 60:4500 -m string --algo bm --icase --hex-string"
    reset = "-j REJECT --reject-with tcp-reset"
    unreach = "-j REJECT --reject-with " + (
        "icmp6-port-unreachable" if v6 else "icmp-port-unreachable"
    )
    start = 48 if v6 else 28  # début des données d'un paquet UDP
    # Sans blocage, seul ce qui cacherait le nom du site est refusé, et seulement ici :
    # ouverture QUIC et résolveurs chiffrés. Un VPN sur le même port n'est pas touché.
    watch = [
        f"-A {CHAIN_OUT} -p udp --dport 443 -m length --length {start + 1200}:65535 "
        f"-m string --algo kmp --from {start + 1} --to {start + 5} --hex-string \"|{quic}|\" "
        + unreach
        for quic in ("00000001", "6b3343cf")
    ] + [
        f"-A {CHAIN_OUT} -p tcp --dport 443 -d {DOH_V6 if v6 else DOH_V4} {reset}",
    ]
    lines = [
        "*filter",
        f":{CHAIN} - [0:0]",
        f":{CHAIN_OUT} - [0:0]",
        # Copie des ouvertures de connexion chiffrée vers le compteur quotidien.
        f"-A {CHAIN_OUT} -p tcp -m length --length 200:65535 -m string --algo kmp "
        f"--from 40 --to 120 --hex-string \"|1603|\" -j NFLOG --nflog-group {limite.GROUP}",
        f"-A {CHAIN_OUT} -o lo -j RETURN",
        f"-A {CHAIN_OUT} -m owner --uid-owner {RESOLVER} -j RETURN",
        *([] if blocked else watch),
        f"-A {CHAIN_OUT} -j {CHAIN}",
    ]
    if not blocked:
        return "\n".join([*lines, "COMMIT", ""])
    lines += [
        # Paquets d'un VPN WireGuard : le trafic qu'il transporte est filtré avant d'y entrer.
        *(
            f"-A {CHAIN} -p udp --dport 443 -m string --algo kmp --from {start} --to {start + 4} "
            f"--hex-string \"|0{n}000000|\" -j RETURN"
            for n in range(1, 5)
        ),
        # QUIC masque le nom du site : les navigateurs repassent en connexion classique.
        f"-A {CHAIN} -p udp --dport 443 {unreach}",
        f"-A {CHAIN} -p udp -m multiport --dports 53,853 {unreach}",
        f"-A {CHAIN} -p tcp -m multiport --dports 53,853 {reset}",
        f"-A {CHAIN} -p tcp --dport 443 -d {DOH_V6 if v6 else DOH_V4} {reset}",
    ]
    for a in allow:
        lines.append(f'-A {CHAIN} {look} "{sni(a)}" -j RETURN')
        lines.append(f'-A {CHAIN} {look} "CONNECT {a}|3a|" -j RETURN')
    for d in (*blocked, *DOH_HOSTS):
        lines.append(f'-A {CHAIN} {look} "{sni(d)}" {reset}')
        lines.append(f'-A {CHAIN} {look} "|2e|{d}" {reset}')
        lines.append(f'-A {CHAIN} {look} "CONNECT {d}|3a|" {reset}')
    return "\n".join([*lines, "COMMIT", ""])


def upstream():
    found = []
    try:
        for line in Path("/run/systemd/resolve/resolv.conf").read_text().splitlines():
            part = line.split()
            if len(part) == 2 and part[0] == "nameserver" and not part[1].startswith("127."):
                found.append(part[1])
    except OSError:
        pass
    return found[:3] or ["1.1.1.2", "9.9.9.9"]


def delegates(blocked, allow):
    zones = " ".join("~" + d for d in (*blocked, *DOH_HOSTS))
    out = {"orbite-blocage": f"[Delegate]\nDNS={SINK}\nDomains={zones}\n"}
    if allow:
        free = " ".join("~" + a for a in allow)
        out["orbite-exceptions"] = f"[Delegate]\nDNS={' '.join(upstream())}\nDomains={free}\n"
    return out


def reload_resolver():
    # Un signal direct : « systemctl reload » attendrait la fin de l'arrêt du garde lui-même.
    return run("systemctl", "kill", "--kill-whom=main", "-s", "HUP", "systemd-resolved")[0]


def refusal(query):
    """Réponse « nom inexistant » à une question DNS, sans durée de conservation."""
    if len(query) < 17:
        return b""
    i = 12
    while i < len(query) and query[i]:
        i += query[i] + 1
    end = i + 5
    if end > len(query):
        return b""
    flags = 0x8000 | (query[2] << 8 & 0x7900) | 0x0083
    return query[:2] + struct.pack("!HHHHH", flags, 1, 0, 0, 0) + query[12:end]


def sink():
    """Résolveur local qui refuse tout ; il ne reçoit que les domaines bloqués."""
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.bind((SINK, 53))
    tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    tcp.bind((SINK, 53))
    tcp.listen(16)

    def loop():
        sel = selectors.DefaultSelector()
        sel.register(udp, selectors.EVENT_READ)
        sel.register(tcp, selectors.EVENT_READ)
        while True:
            for key, _ in sel.select():
                try:
                    if key.fileobj is udp:
                        q, peer = udp.recvfrom(4096)
                        if r := refusal(q):
                            udp.sendto(r, peer)
                    else:
                        c, _ = tcp.accept()
                        with c:
                            c.settimeout(1)
                            q = c.recv(4096)[2:]
                            if r := refusal(q):
                                c.sendall(struct.pack("!H", len(r)) + r)
                except OSError:
                    pass

    threading.Thread(target=loop, daemon=True).start()


def handlers():
    """Programmes installés qui déclarent ouvrir les pages web, donc aussi les futurs navigateurs."""
    names = set()
    for path in Path("/usr/share/applications").glob("*.desktop"):
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        if "x-scheme-handler/https" in text and (m := re.search(r"^Exec=(\S+)", text, re.M)):
            names.add(os.path.basename(m[1].strip('"'))[:15])
    return names


def is_browser(name):
    return bool(BROWSERS.search(name)) or name in handlers()


class System:
    def __init__(self):
        self.done = None  # règles effectivement en place
        self.files = {}

    def addresses(self, names):
        found = set()

        def look(host):
            try:
                for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM):
                    found.add(info[4][0])
            except OSError:
                pass

        jobs = [
            threading.Thread(target=look, args=(prefix + n,), daemon=True)
            for n in names
            for prefix in ("", "www.", "api.", "web.", "m.")
        ]
        for j in jobs:
            j.start()
        end = time.monotonic() + 3
        for j in jobs:
            j.join(max(0, end - time.monotonic()))
        return set(found)

    def cut(self, targets):
        """Ferme les connexions déjà ouvertes vers les sites bloqués, et celles des proxys."""
        targets = sorted(targets)
        for i in range(0, len(targets), 40):
            expr = []
            for t in targets[i : i + 40]:
                expr += ["or"] if expr else []
                expr += ["dst", f"[{t}]" if ":" in t and "[" not in t else t]
            run("ss", "-K", "-H", "-t", "-n", "(", *expr, ")")
        # Un navigateur garde ses connexions ouvertes : toutes sont coupées, puis se rétablissent
        # seules pour les sites permis.
        names = handlers()
        ok, out = run("ss", "-H", "-t", "-n", "-p", "state", "established")
        for line in out.splitlines() if ok else []:
            part = line.split()
            if len(part) < 5:
                continue
            owners = re.findall(r'"([^"]+)"', part[4])
            if not any(BROWSERS.search(o) or o in names for o in owners):
                continue
            host, _, port = part[3].rpartition(":")
            if host.startswith(("127.", "[::1]", "[::ffff:127.")):
                continue
            run("ss", "-K", "-H", "-t", "-n", "dst", host, "dport", "=", ":" + port)

    def jumps(self):
        ok = True
        for tool in ("iptables", "ip6tables"):
            for hook, chain in (("OUTPUT", CHAIN_OUT), ("FORWARD", CHAIN)):
                if not run(tool, "-w", "5", "-C", hook, "-j", chain)[0]:
                    ok = run(tool, "-w", "5", "-I", hook, "1", "-j", chain)[0] and ok
        return ok

    def intact(self):
        for name, text in self.files.items():
            try:
                if (DELEGATES / f"{name}.dns-delegate").read_text() != text:
                    return False
            except OSError:
                return False
        for tool in ("iptables", "ip6tables"):
            ok, out = run(tool, "-w", "5", "-S")
            if not ok or not all(
                x in out
                for x in (
                    f"-A OUTPUT -j {CHAIN_OUT}",
                    f"-A FORWARD -j {CHAIN}",
                    f"-A {CHAIN_OUT} -j {CHAIN}",
                )
            ):
                return False
            if out.count(f"-A {CHAIN} ") < 2 * len(self.done[0]):
                return False
        return True

    def enforce(self, want):
        blocked, allow = want
        fresh = bool(set(blocked) - set(self.done[0] if self.done else ()))
        known = self.addresses(blocked) if fresh else set()
        ok = True
        for tool, v6 in (("iptables-restore", False), ("ip6tables-restore", True)):
            good, err = run(tool, "-w", "5", "-n", data=firewall(blocked, allow, v6))
            if not good:
                log("pare-feu refusé", tool, err.strip()[:300])
            ok = good and ok
        ok = self.jumps() and ok
        files = delegates(blocked, allow)
        DELEGATES.mkdir(parents=True, exist_ok=True)
        DELEGATES.chmod(0o755)
        for path in DELEGATES.glob("orbite-*.dns-delegate"):
            if path.stem not in files:
                path.unlink(missing_ok=True)
        for name, text in files.items():
            path = DELEGATES / f"{name}.dns-delegate"
            path.write_text(text)
            path.chmod(0o644)
        ok = reload_resolver() and ok
        run("resolvectl", "flush-caches")
        self.files = files
        self.done = want if ok else None
        if fresh:
            nets = [n for d, group in SHARED_NETS.items() if d in blocked for n in group]
            self.cut(known | set(nets))
            log(f"blocage actif : {len(blocked)} domaines" if ok else "blocage incomplet")
        elif not blocked:
            log("surveillance active" if ok else "surveillance incomplète")

    def clear(self):
        had = False
        for path in DELEGATES.glob("orbite-*.dns-delegate"):
            path.unlink(missing_ok=True)
            had = True
        if had:
            reload_resolver()
            run("resolvectl", "flush-caches")
        for tool in ("iptables", "ip6tables"):
            ok, rules = run(tool, "-w", "5", "-S")
            if not ok or CHAIN not in rules:
                continue
            for hook, chain in (("OUTPUT", CHAIN_OUT), ("FORWARD", CHAIN)):
                while run(tool, "-w", "5", "-D", hook, "-j", chain)[0]:
                    pass
            for chain in (CHAIN_OUT, CHAIN):
                run(tool, "-w", "5", "-F", chain)
            for chain in (CHAIN_OUT, CHAIN):
                run(tool, "-w", "5", "-X", chain)
            had = True
        self.done = None
        self.files = {}
        if had:
            log("blocage levé")


def answer(lock, daily, client):
    """Une demande par connexion, réservée à l'utilisateur de la session."""
    client.settimeout(1)
    raw = client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    peer = struct.unpack("3i", raw)[1]
    if peer not in (0, UID):
        return
    try:
        op, p = json.loads(client.makefile("rb").readline(65536))
        if not isinstance(op, str) or not isinstance(p, dict):
            raise ValueError("Demande invalide.")
        now = daily.now(time.time(), time.clock_gettime(time.CLOCK_BOOTTIME), limite.synced())
        if op == "seen":
            daily.seen(p, time.monotonic())
        elif op == "code":
            # Seul l'assistant lancé après la saisie du mot de passe a ce droit.
            if peer != 0:
                raise ValueError("Mot de passe administrateur requis.")
            daily.code(now)
        else:
            lock.apply(op, p, time.time())
        msg = {"ok": {**lock.apply("status", {}, time.time()), "daily": daily.status(now)}}
    except (ValueError, TypeError, OSError) as ex:
        msg = {"error": str(ex)}
    try:
        client.sendall(json.dumps(msg).encode() + b"\n")
    except OSError:
        pass


def main():
    os.umask(0o077)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    lock = Lock(STATE)
    daily = limite.Daily(DAILY)
    system = System()
    sink()
    traffic = limite.Traffic(is_browser)
    traffic.start()
    stop = []
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.append(1))
    SOCK.unlink(missing_ok=True)
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(str(SOCK))
    os.chown(SOCK, UID, 0)
    SOCK.chmod(0o600)
    srv.listen(16)
    srv.settimeout(1)
    checked = saved = 0.0
    last = time.monotonic()
    system.clear()  # restes éventuels d'un arrêt brutal
    log("garde prêt")
    while not stop:
        try:
            client, _ = srv.accept()
            with client:
                answer(lock, daily, client)
        except OSError:
            pass
        mono = time.monotonic()
        now = daily.now(time.time(), time.clock_gettime(time.CLOCK_BOOTTIME), limite.synced())
        if mono - last >= 1:
            at, _, studio, blind = daily.report
            seen = traffic.poll(mono, mono - at < limite.FRESH, studio, blind)
            ended = daily.add(seen, mono - last, now, mono)
            last = mono
            if ended or mono - saved > 15:
                daily.save()
                saved = mono
        want = lock.effective(time.time(), daily.closed(now))
        if not want[0] and daily.opened(now):
            if system.done or system.files:
                system.clear()
        elif system.done != want:
            system.enforce(want)
            checked = time.monotonic()
        elif time.monotonic() - checked > (5 if want[0] else 20):
            checked = time.monotonic()
            if not system.intact():
                log("règles modifiées, remise en place")
                system.enforce(want)
    daily.save()
    system.clear()
    SOCK.unlink(missing_ok=True)


def ask(op):
    """Une demande au garde en service, faite avec les droits système."""
    with socket.socket(socket.AF_UNIX) as c:
        c.settimeout(5)
        c.connect(str(SOCK))
        c.sendall(json.dumps([op, {}]).encode() + b"\n")
        msg = json.loads(c.makefile("rb").readline() or b"{}")
    if "ok" not in msg:
        print(msg.get("error", "Garde muet."), file=sys.stderr)
        return 1
    print(json.dumps(msg["ok"]["daily"]))
    return 0


def removable():
    """Le retrait suit la même règle que l'ouverture : cinq saisies d'abord."""
    if not DAILY.exists():
        return 0
    daily = limite.Daily(DAILY)
    now = daily.now(time.time(), 0, limite.synced())
    return 0 if daily.opened(now) else 1


if __name__ == "__main__":
    sys.exit(
        {
            "--code": lambda: ask("code"),  # lancé par pkexec, mot de passe accepté
            "--status": lambda: ask("status"),
            "--retirable": removable,
        }.get("".join(sys.argv[1:]), main)()
    )
