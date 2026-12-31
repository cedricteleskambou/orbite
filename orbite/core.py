"""Local rules and activity ledger. No Hyprland or GUI imports."""

import json
import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

DEFAULTS = dict(
    tracking=False,
    quiet=False,
    workspace=False,
    morning=False,
    model="",
    idle=True,
    friction=False,
)

SOCIAL_DOMAINS = [
    "x.com",
    "twitter.com",
    "youtube.com",
    "instagram.com",
    "facebook.com",
    "tiktok.com",
    "reddit.com",
    "linkedin.com",
    "threads.net",
    "threads.com",
    "snapchat.com",
    "pinterest.com",
    "bsky.app",
    "discord.com",
]

# Adresses annexes d'un même réseau, utiles au blocage de tout l'ordinateur.
SOCIAL_ALIASES = {
    "x.com": ["twitter.com", "twimg.com"],
    "youtube.com": [
        "youtu.be",
        "youtube-nocookie.com",
        "googlevideo.com",
        "youtubei.googleapis.com",
    ],
    "instagram.com": ["cdninstagram.com"],
    "facebook.com": ["fb.com", "fb.watch"],
    "tiktok.com": ["tiktokv.com", "tiktokcdn.com"],
    "reddit.com": ["redd.it"],
    "linkedin.com": ["licdn.com", "lnkd.in"],
    "pinterest.com": ["pinterest.fr", "pin.it"],
    "discord.com": ["discord.gg", "discordapp.com"],
}

# Classes de fenêtre par navigateur : autoriser l'application autorise ses sites non sociaux.
BROWSER_CLASSES = {
    "Ardia": ("ardia",),
    "Brave": ("brave-browser", "brave"),
    "Chrome": ("google-chrome", "chrome"),
    "Chromium": ("chromium",),
    "Edge": ("microsoft-edge",),
    "Firefox": ("firefox",),
    "Vivaldi": ("vivaldi", "vivaldi-stable"),
    "Zen": ("zen",),
}

# Délai entre la demande d'arrêt et la levée du blocage.
STOP_WAIT = 600

DAILY_REASON = "15 min atteintes, retour à minuit"

CREATOR_EXCEPTIONS = [
    "studio.youtube.com",
    "business.facebook.com",
]

DEFAULT_PRESETS = [
    dict(
        id="preset-chatgpt",
        name="Contenu · ChatGPT",
        minutes=50,
        mode="strict",
        resources=["chatgpt", "chatgpt.com"],
        blocked_sites=[],
        exclude=[],
    ),
    dict(
        id="preset-dev",
        name="Développement",
        minutes=90,
        mode="strict",
        resources=["code", "dev.zed.zed", "foot", "github.com", "localhost"],
        blocked_sites=[],
        exclude=[],
    ),
    dict(
        id="preset-nosocial",
        name="Sans réseaux sociaux",
        minutes=60,
        mode="blacklist",
        resources=[],
        blocked_sites=list(SOCIAL_DOMAINS),
        exclude=list(CREATOR_EXCEPTIONS),
    ),
]


NET_DOMAIN = re.compile(
    r"(?=.{4,100}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]+"
)


def clean(s, n=140, optional=False):
    if (
        not isinstance(s, str)
        or len(s) > n
        or (not s.strip() and not optional)
        or any(ord(c) < 32 for c in s)
    ):
        raise ValueError("Champ vide, trop long ou invalide.")
    return s.strip()


def number(x, a, b):
    if type(x) is not int or not a <= x <= b:
        raise ValueError(f"Valeur attendue entre {a} et {b}.")
    return x


def day():
    return date.today().isoformat()


def hostname(url):
    try:
        u = urlsplit(url if "://" in url else "https://" + url)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
            return ""
        return (
            u.hostname.lower().rstrip(".").encode("idna").decode("ascii").removeprefix("www.")
        )
    except (ValueError, UnicodeError):
        return ""


def resource(v):
    s = clean(v, 1000)
    if "://" in s:
        check = s[:-1] if s.endswith("*") else s
        u = urlsplit(check)
        if not hostname(check) or u.scheme not in ("http", "https") or " " in s:
            raise ValueError("Lien non valide.")
        _ = u.port
        return s
    exact = s.startswith("=")
    body = s[1:] if exact else s
    if not body or not re.fullmatch(r"[\w.+@:-]+", body):
        raise ValueError("Utiliser une classe, un domaine ou une URL complète.")
    norm = body.lower().removeprefix("www.")
    return ("=" + norm) if exact else norm


def is_site_rule(rule):
    if not isinstance(rule, str) or not rule:
        return False
    if "://" in rule or rule.startswith("=") or rule == "localhost":
        return True
    if "." not in rule:
        return False
    return not re.match(r"^(org|com|io|dev|net|app)\.", rule, re.I)


def covers(domain, name):
    return name == domain or name.endswith("." + domain)


def social_of(rule):
    """Réseau social visé par une règle de site, ou chaîne vide."""
    name = hostname(rule.lstrip("=").rstrip("*"))
    for d in SOCIAL_DOMAINS:
        if any(covers(x, name) for x in (d, *SOCIAL_ALIASES.get(d, []))):
            return d
    return ""


def video(url):
    u = urlsplit(url)
    h = hostname(url)
    if h == "youtu.be":
        return u.path.strip("/")
    if h in ("youtube.com", "m.youtube.com") and u.path == "/watch":
        return parse_qs(u.query).get("v", [""])[0]
    return ""


def allows(rule, url):
    h = hostname(url)
    if not h:
        return False
    if "://" not in rule:
        exact = rule.startswith("=")
        raw = rule[1:] if exact else rule
        name = hostname(raw)
        if not name or not ("." in raw or raw == "localhost"):
            return False
        return h == name if exact else (h == name or h.endswith("." + name))
    try:
        if rule.endswith("*"):
            prefix = rule[:-1]
            a, b = urlsplit(prefix), urlsplit(url)
            return (
                a.scheme == b.scheme
                and hostname(prefix) == h
                and a.port == b.port
                and (b.path or "/").startswith(a.path or "/")
            )
        v = video(rule)
        if v:
            return v == video(url)
        a, b = urlsplit(rule), urlsplit(url)
        return (a.scheme, a.hostname, a.port, a.path or "/", a.query, a.fragment) == (
            b.scheme,
            b.hostname,
            b.port,
            b.path or "/",
            b.query,
            b.fragment,
        )
    except ValueError:
        return False


def matches(rule, kind, target):
    return rule.casefold() == target.casefold() if kind == "app" else allows(rule, target)


PROFILES = [
    (
        "contenu|chatgpt|ia|prompt|script|post|réseau|publication|créat|vidéo|miniature|design",
        [
            "chatgpt",
            "chatgpt.com",
            "claude.ai",
            "studio.youtube.com",
            "canva.com",
            "figma.com",
        ],
    ),
    (
        "thèse|tfc|rédig|mémoire|rapport|écri|recherche|article|bibliogr|rédac",
        [
            "libreoffice-writer",
            "onlyoffice",
            "org.gnome.papers",
            "org.gnome.evince",
            "scholar.google.com",
            "docs.google.com",
        ],
    ),
    (
        "code|logiciel|programm|dévelop|debug|python",
        ["code", "dev.zed.zed", "foot", "github.com", "docs.python.org"],
    ),
    (
        "calcul|compt|financ|tableur|budget|excel",
        ["libreoffice-calc", "onlyoffice", "sheets.google.com"],
    ),
    ("réunion|appel|conférence", ["teams.microsoft.com", "meet.google.com", "zoom.us"]),
]


def suggestions(title, available=()):
    for pattern, choices in PROFILES:
        if re.search(pattern, title.lower()):
            apps = [a for a in choices if a in available]
            return list(
                dict.fromkeys(
                    (apps or choices[:2])
                    + [r for r in choices if r.endswith((".com", ".org", ".us"))]
                )
            )
    return []


def uid():
    return uuid4().hex


def lookup(rows, id):
    for r in rows:
        if r["id"] == id:
            return r
    raise ValueError("Élément introuvable.")


class Engine:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA busy_timeout=3000")
        self.db.executescript("""
    CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS usage(day TEXT, hour INTEGER, kind TEXT, name TEXT, source TEXT, seconds REAL, opens INTEGER, PRIMARY KEY(day,hour,kind,name,source));
    """)
        row = self.db.execute("SELECT data FROM state").fetchone()
        self.s = dict(
            tasks=[],
            limits=[],
            session=None,
            notes=[],
            log=[],
            history=[],
            settings=DEFAULTS.copy(),
            profiles={},
            presets=[dict(p) for p in DEFAULT_PRESETS],
            pending_restore={},
            morning_day="",
        )
        if row:
            self.s.update(json.loads(row[0]))
        self.s["settings"] = {**DEFAULTS, **self.s["settings"]}
        if not isinstance(self.s.get("presets"), list):
            self.s["presets"] = [dict(p) for p in DEFAULT_PRESETS]
        # Les réseaux ajoutés depuis rejoignent une seule fois le profil enregistré.
        if self.s.get("social_version", 1) < 2:
            for p in self.s["presets"]:
                if p.get("id") == "preset-nosocial":
                    p["blocked_sites"] = list(
                        dict.fromkeys(p.get("blocked_sites", []) + SOCIAL_DOMAINS)
                    )
            self.s["social_version"] = 2
        self.last = None
        self.last_block = ("", 0)
        self.dirty = False
        self.policy_version = 1
        self.daily = {}  # limite quotidienne, tenue et transmise par le garde système
        self._usage_day = ""
        self._usage_cache = {}

    def _bump(self):
        self.policy_version += 1

    def _usage_today(self):
        today = day()
        if self._usage_day != today:
            self._usage_cache = {}
            for k, n, sec, opens in self.db.execute(
                "SELECT kind,name,SUM(seconds),SUM(opens) FROM usage WHERE day=? GROUP BY kind,name",
                (today,),
            ):
                self._usage_cache[(k, n)] = [float(sec or 0.0), int(opens or 0)]
            self._usage_day = today
        return self._usage_cache

    def save(self):
        self.db.execute(
            "INSERT OR REPLACE INTO state VALUES(1,?)",
            (json.dumps(self.s, ensure_ascii=False),),
        )
        self.db.commit()
        self.dirty = False

    @property
    def live(self):
        r = self.s["session"]
        return r if r and r["status"] != "review" else None

    def tick(self, now=None):
        r = self.live
        now = time.time() if now is None else now
        if r and r["status"] == "running" and r["until"] <= now:
            self.finish("Durée atteinte", r["until"])
        elif r and r.get("stopAt") and r["stopAt"] <= now:
            self.finish(r.get("stopReason") or "Arrêt anticipé", r["stopAt"])
        pending = self.s["limits"]
        keep = [x for x in pending if not x.get("until") or now < x["until"]]
        if keep != pending:
            self.s["limits"] = keep
            self._bump()
            self.save()

    def finish(self, reason, now):
        r = self.live
        if not r:
            raise ValueError("Pas de session active.")
        left = r["left"] if r["status"] == "paused" else max(0, r["until"] - now)
        elapsed = max(0, min(r["minutes"] * 60, round(r["minutes"] * 60 - left)))
        r.update(
            status="review",
            reason=reason,
            ended=now,
            elapsed=elapsed,
            paused=max(0, round(now - r["started"]) - elapsed),
        )
        r.pop("stopAt", None)
        r.pop("stopReason", None)
        # Un minuteur lancé depuis la barre se range seul, sans bilan à remplir.
        if r.get("quick"):
            self._archive("done" if reason == "Durée atteinte" else "partial")
        self._bump()
        self.save()

    def _archive(self, outcome):
        rec = self.s["session"]
        rec["result"] = outcome
        for t in self.s["tasks"]:
            if t["id"] == rec["task"]:
                t["done"] = outcome == "done"
        self.s["history"].insert(0, rec)
        self.s["session"] = None

    def _clean_list(self, values, limit=60):
        if not isinstance(values, list) or len(values) > limit:
            raise ValueError(f"Maximum {limit} ressources.")
        return list(dict.fromkeys(resource(x) for x in values))

    def _start_task(self, t, now):
        self.s["session"] = dict(
            title=t["title"],
            project=t.get("project", ""),
            goal=t.get("goal", ""),
            minutes=t["minutes"],
            resources=list(t.get("resources", [])),
            mode=t.get("mode", "strict"),
            blocked_sites=list(t.get("blocked_sites", [])),
            exclude=list(t.get("exclude", [])),
            task=t["id"],
            started=now,
            until=now + t["minutes"] * 60,
            status="running",
            attempts=0,
            extras=[],
            id=uid(),
        )
        self._bump()

    def apply(self, action, p):
        self.tick()
        s = self.s
        r = self.live
        now = time.time()
        result = None
        if action == "settings":
            cfg = DEFAULTS.copy()
            for k, v in p.items():
                if k not in cfg or type(v) is not type(cfg[k]):
                    raise ValueError("Réglage invalide.")
                if k == "model":
                    clean(v, 100, True)
            s["settings"].update(p)
            self._bump()
        elif action == "task":
            resources = self._clean_list(p.get("resources", []))
            mode = p.get("mode", "strict")
            if mode not in ("strict", "blacklist"):
                raise ValueError("Mode de focus invalide.")
            blocked_sites = self._clean_list(p.get("blocked_sites", []))
            exclude = self._clean_list(p.get("exclude", []))
            when = date.fromisoformat(p.get("day", day())).isoformat()
            fields = dict(
                title=clean(p["title"]),
                goal=clean(p.get("goal", ""), 300, True),
                project=clean(p.get("project", ""), 60, True),
                minutes=number(p["minutes"], 1, 480),
                resources=resources,
                mode=mode,
                blocked_sites=blocked_sites,
                exclude=exclude,
                day=when,
                priority=bool(p.get("priority", False)),
            )
            if p.get("id"):
                task = lookup(s["tasks"], p["id"])
                if r and r["task"] == task["id"]:
                    raise ValueError("Accès figés pendant la session.")
            else:
                task = dict(id=uid(), done=False)
                s["tasks"].append(task)
            if fields["priority"]:
                for t in s["tasks"]:
                    if t.get("day") == when:
                        t["priority"] = False
            task.update(fields)
            if fields["project"]:
                s["profiles"][fields["project"]] = resources
            result = task
        elif action in ("removeTask", "toggleTask"):
            t = lookup(s["tasks"], p["id"])
            if s["session"] and s["session"]["task"] == t["id"]:
                raise ValueError("Terminer le bilan avant de modifier la tâche.")
            if action == "removeTask":
                s["tasks"].remove(t)
            else:
                t["done"] = not t["done"]
        elif action == "start":
            if s["session"]:
                raise ValueError("Une session ou un bilan reste ouvert.")
            t = lookup(s["tasks"], p["id"])
            if t["done"]:
                raise ValueError("Tâche déjà terminée.")
            self._start_task(t, now)
        elif action == "quickStart":
            quick = p.get("quick") is True
            if quick and s["session"] and not r:
                self._archive("retry")
            if s["session"]:
                raise ValueError("Une session ou un bilan reste ouvert.")
            preset = lookup(s["presets"], p["presetId"]) if p.get("presetId") else None
            title = clean(p.get("title") or (preset["name"] if preset else ""))
            mins = number(p.get("minutes", preset["minutes"] if preset else 50), 1, 480)
            mode = p.get("mode", preset.get("mode", "strict") if preset else "strict")
            if mode not in ("strict", "blacklist"):
                raise ValueError("Mode de focus invalide.")
            resources = self._clean_list(
                p.get("resources", preset.get("resources", []) if preset else [])
            )
            blocked_sites = self._clean_list(
                p.get("blocked_sites", preset.get("blocked_sites", []) if preset else [])
            )
            exclude = self._clean_list(
                p.get("exclude", preset.get("exclude", []) if preset else [])
            )
            today_str = day()
            task = next(
                (t for t in s["tasks"] if t["day"] == today_str and not t["done"] and t["title"] == title),
                None,
            )
            if not task:
                task = dict(id=uid(), done=False)
                s["tasks"].append(task)
            task.update(
                title=title,
                goal=clean(p.get("goal", ""), 300, True),
                project=clean(p.get("project", preset["name"] if preset else ""), 60, True),
                minutes=mins,
                resources=resources,
                mode=mode,
                blocked_sites=blocked_sites,
                exclude=exclude,
                day=today_str,
                priority=bool(p.get("priority", False)),
            )
            self._start_task(task, now)
            if quick:
                s["session"]["quick"] = True
            result = s["session"]
        elif action == "savePreset":
            mode = p.get("mode", "strict")
            if mode not in ("strict", "blacklist"):
                raise ValueError("Mode de focus invalide.")
            entry = dict(
                id=clean(p["id"], 64) if p.get("id") else uid(),
                name=clean(p["name"], 80),
                minutes=number(p.get("minutes", 50), 1, 480),
                mode=mode,
                resources=self._clean_list(p.get("resources", [])),
                blocked_sites=self._clean_list(p.get("blocked_sites", [])),
                exclude=self._clean_list(p.get("exclude", [])),
            )
            s["presets"] = [x for x in s["presets"] if x["id"] != entry["id"]]
            s["presets"].append(entry)
            result = entry
        elif action == "removePreset":
            s["presets"].remove(lookup(s["presets"], p["id"]))
        elif action == "socialHold":
            if p.get("off"):
                social = set(SOCIAL_DOMAINS)
                s["limits"] = [
                    x for x in s["limits"] if not (x["kind"] == "hold" and x["target"] in social)
                ]
            else:
                v = number(p.get("minutes", 60), 1, 1440)
                until = now + v * 60
                for dom in SOCIAL_DOMAINS:
                    ex = [e for e in CREATOR_EXCEPTIONS if e.endswith("." + dom)]
                    s["limits"] = [x for x in s["limits"] if (x["target"], x["kind"]) != (dom, "hold")]
                    s["limits"].append(
                        dict(id=uid(), target=dom, kind="hold", value=v, until=until, exclude=ex)
                    )
            self._bump()
        elif action == "pause" and r and r["status"] == "running":
            r.update(status="paused", left=max(0, r["until"] - now), pauseAt=now)
            self._bump()
        elif action == "resume" and r and r["status"] == "paused":
            r.update(status="running", until=now + r["left"])
            self._bump()
        elif action == "stop":
            if not r:
                raise ValueError("Pas de session active.")
            if not r.get("stopAt"):
                r["stopReason"] = clean(p.get("reason", "Arrêt anticipé"))
                r["stopAt"] = now + STOP_WAIT
                self._bump()
            result = r["stopAt"]
        elif action == "keepGoing" and r:
            r.pop("stopAt", None)
            r.pop("stopReason", None)
            self._bump()
        elif action == "review" and s["session"] and not r:
            rec = s["session"]
            if p["result"] not in ["done", "partial", "retry"]:
                raise ValueError("Résultat non valide.")
            rec["result"] = p["result"]
            lookup(s["tasks"], rec["task"])["done"] = rec["result"] == "done"
            s["history"].insert(0, rec)
            s["session"] = None
            self._bump()
        elif action == "note":
            s["notes"].insert(
                0,
                dict(
                    id=uid(),
                    text=clean(p["text"], 400),
                    at=now,
                    done=False,
                    task=r["task"] if r else None,
                ),
            )
        elif action == "toggleNote":
            n = lookup(s["notes"], p["id"])
            n["done"] = not n["done"]
        elif action == "exception" and r:
            if social_of(resource(p["target"])):
                raise ValueError("Réseau social verrouillé jusqu’à la fin de la session.")
            r["extras"].append(
                dict(
                    target=resource(p["target"]),
                    reason=clean(p["reason"]),
                    until=now + 60 * number(p["minutes"], 1, 30),
                )
            )
            self._bump()
        elif action == "limit":
            kind = p["kind"]
            if kind not in ("minutes", "opens", "hold"):
                raise ValueError("Unité inconnue.")
            v = number(p["value"], 1, 1440)
            target = resource(p["target"])
            if "://" in target:
                target = hostname(target)
            exclude = self._clean_list(p.get("exclude", []), 20)
            s["limits"] = [x for x in s["limits"] if (x["target"], x["kind"]) != (target, kind)]
            s["limits"].append(
                dict(
                    id=uid(),
                    target=target,
                    kind=kind,
                    value=v,
                    until=now + v * 60 if kind == "hold" else 0,
                    exclude=exclude,
                )
            )
            self._bump()
        elif action == "removeLimit":
            s["limits"].remove(lookup(s["limits"], p["id"]))
            self._bump()
        elif action == "clearUsage" and not r:
            self.db.execute("DELETE FROM usage")
            self._usage_cache.clear()
            self._usage_day = day()
            self.last = None
            s["log"] = []
            self._bump()
        else:
            raise ValueError("Action indisponible dans cet état.")
        self.save()
        return result

    def blocked(self, kind, target, source=None, session=True):
        """source distinguishes browsers for the opens cap; session=False checks explicit limits only."""
        if not target:
            return ""
        name = hostname(target) if kind == "site" else target
        if kind == "site" and self.spent(name):
            return DAILY_REASON
        current = self.last is not None and (
            self.last == (kind, name, source)
            if source is not None
            else self.last[:2] == (kind, name)
        )
        now = time.time()
        usage_cache = None
        for x in self.s["limits"]:
            if not matches(x["target"], kind, target):
                continue
            if kind == "site" and any(allows(ex, target) for ex in x.get("exclude", [])):
                continue
            if x["kind"] == "hold":
                if x["until"] > now:
                    return "Blocage temporaire"
                continue
            if not self.s["settings"]["tracking"]:
                continue
            if usage_cache is None:
                usage_cache = self._usage_today()
            used = sum(
                (sec / 60 if x["kind"] == "minutes" else count)
                for (k, n), (sec, count) in usage_cache.items()
                if k == kind and matches(x["target"], kind, n)
            )
            if x["kind"] == "opens" and current:
                continue
            if used >= x["value"]:
                return "Limite quotidienne"
        if session and self.live:
            r = self.live
            extras = [x["target"] for x in r["extras"] if now < x["until"]]
            if r.get("mode") == "blacklist":
                if any(matches(k, kind, target) for k in extras):
                    return ""
                if kind == "site" and any(allows(ex, target) for ex in r.get("exclude", [])):
                    return ""
                if any(matches(k, kind, target) for k in r.get("blocked_sites", [])):
                    return "Distraction bloquée"
                return ""
            if kind == "site" and self.browser_open(source):
                net = self.network(now)["session"]
                if any(covers(a, name) for a in net["allow"]):
                    return ""
                if any(covers(d, name) for d in net["domains"]):
                    return "Distraction bloquée"
                return ""
            rules = r["resources"] + extras
            if not any(matches(k, kind, target) for k in rules):
                return "Hors de la tâche"
        return ""

    def spent(self, name):
        """Vrai si le temps du jour de ce réseau est épuisé."""
        d = self.daily
        return (
            bool(d)
            and any(
                n["id"] in d["blocked"] and any(covers(x, name) for x in n["domains"])
                for n in d["nets"]
            )
            and not any(covers(f, name) for f in d["free"])
        )

    def browser_open(self, source):
        """Session stricte qui autorise le navigateur entier, hors réseaux sociaux."""
        r = self.live
        if not r or not source or r.get("mode", "strict") != "strict":
            return False
        now = time.time()
        rules = r["resources"] + [x["target"] for x in r["extras"] if now < x["until"]]
        return any(c in rules for c in BROWSER_CLASSES.get(source.split()[0], ()))

    def policy(self, source=None):
        """Snapshot compact des règles web actives pour filtrage instantané côté extension."""
        now = time.time()
        r = self.live
        usage_cache = self._usage_today() if self.s["settings"]["tracking"] else {}
        nets = self.daily.get("nets", [])
        blocked_sites = [
            dict(rule=x, reason=DAILY_REASON, exclude=list(self.daily["free"]))
            for n in nets
            if n["id"] in self.daily["blocked"]
            for x in n["domains"]
        ]
        exclude_sites = []
        for x in self.s["limits"]:
            if not is_site_rule(x["target"]):
                continue
            tripped = False
            if x["kind"] == "hold":
                tripped = x["until"] > now
            elif self.s["settings"]["tracking"]:
                used = sum(
                    (sec / 60 if x["kind"] == "minutes" else count)
                    for (k, n), (sec, count) in usage_cache.items()
                    if k == "site" and matches(x["target"], "site", n)
                )
                is_cur = (
                    x["kind"] == "opens"
                    and self.last is not None
                    and self.last[0] == "site"
                    and matches(x["target"], "site", self.last[1])
                )
                tripped = used >= x["value"] and not is_cur
            if tripped:
                blocked_sites.append(
                    dict(
                        rule=x["target"],
                        reason="Blocage temporaire" if x["kind"] == "hold" else "Limite quotidienne",
                        exclude=list(x.get("exclude", [])),
                    )
                )
        allowed_sites = []
        session_mode = "none"
        strict_youtube = False
        if r:
            extras = [x["target"] for x in r["extras"] if now < x["until"]]
            session_mode = r.get("mode", "strict")
            whole = self.browser_open(source)
            if whole:
                session_mode = "blacklist"
            if session_mode == "blacklist" and source:
                net = self.network(now)["session"]
                listed = [] if whole else r.get("blocked_sites", [])
                for d in net["domains"]:
                    if d not in listed:
                        blocked_sites.append(
                            dict(rule=d, reason="Distraction bloquée", exclude=net["allow"])
                        )
            if session_mode == "blacklist":
                exclude_sites = list(r.get("exclude", [])) + [e for e in extras if is_site_rule(e)]
                for k in [] if whole else r.get("blocked_sites", []):
                    if is_site_rule(k):
                        blocked_sites.append(
                            dict(rule=k, reason="Distraction bloquée", exclude=exclude_sites)
                        )
            else:
                allowed_sites = [k for k in (r["resources"] + extras) if is_site_rule(k)]
                strict_youtube = not any(
                    k in ("youtube.com", "youtu.be", "=youtube.com") for k in allowed_sites
                )
        return dict(
            version=self.policy_version,
            session=bool(r),
            mode=session_mode,
            task=r["title"] if r else "",
            until=r["until"] if (r and r["status"] == "running") else 0,
            paused=bool(r and r["status"] == "paused"),
            allowed_sites=allowed_sites,
            blocked_sites=blocked_sites,
            exclude_sites=exclude_sites,
            strict_youtube=strict_youtube,
            watched=[x for n in nets for x in n["domains"]],
        )

    def network(self, now=None):
        """Domaines à bloquer sur tout l'ordinateur : verrou de session, puis limites."""
        now = time.time() if now is None else now
        r = self.live

        def expand(names):
            out = []
            for n in names:
                out += [n, *SOCIAL_ALIASES.get(n, [])]
            return [d for d in dict.fromkeys(out) if NET_DOMAIN.fullmatch(d)]

        def plain(rules):
            return [hostname(x.lstrip("=").rstrip("*")) for x in rules if is_site_rule(x)]

        def holes(names, free):
            return [
                f for f in dict.fromkeys(free) if any(covers(d, f) and d != f for d in names)
            ]

        session = None
        if r:
            strict = r.get("mode", "strict") == "strict"
            free = plain(r["resources"] if strict else r.get("exclude", []))
            wanted = list(SOCIAL_DOMAINS)
            if not strict:
                wanted += [d for d in plain(r.get("blocked_sites", [])) if d not in wanted]
            # Un réseau choisi avant le départ pour la tâche reste ouvert.
            opened = {
                d for d in SOCIAL_DOMAINS if {d, *SOCIAL_ALIASES.get(d, [])} & set(free)
            }
            names = expand([d for d in wanted if d not in opened and d not in free])
            until = now + r["left"] if r["status"] == "paused" else r["until"]
            session = dict(domains=names, allow=holes(names, free), until=until)
        midnight = datetime.combine(date.today() + timedelta(days=1), datetime.min.time())
        soft, free = {}, []
        limits = {(x["target"], x["kind"]): x for x in self.s["limits"]}
        for item in self.policy()["blocked_sites"]:
            if item["reason"] not in ("Blocage temporaire", "Limite quotidienne"):
                continue
            hold = limits.get((item["rule"], "hold"))
            end = (
                hold["until"]
                if hold and item["reason"] == "Blocage temporaire"
                else midnight.timestamp()
            )
            for d in expand(plain([item["rule"]])):
                soft[d] = max(soft.get(d, 0), end)
            free += plain(item["exclude"])
        return dict(session=session, soft=soft, soft_allow=holes(soft, free))

    def session_allows_sites(self):
        r = self.live
        if not r:
            return True
        if r.get("mode") == "blacklist":
            return True
        now = time.time()
        rules = r["resources"] + [x["target"] for x in r["extras"] if now < x["until"]]
        return any(is_site_rule(k) for k in rules)

    def deny(self, name, reason):
        now = time.time()
        if self.last_block[0] != name or now - self.last_block[1] > 4:
            if self.live:
                self.live["attempts"] += 1
            # Without tracking, keep only the count: no domain or app name is stored.
            shown = name if self.s["settings"]["tracking"] else "Accès masqué"
            self.s["log"] = [dict(at=now, name=shown, reason=reason)] + self.s["log"][:99]
            self.last_block = (name, now)
            self.dirty = True
        self.last = None

    def observe(self, kind, target, source, seconds):
        if not self.s["settings"]["tracking"] or seconds <= 0:
            return
        name = hostname(target) if kind == "site" else target
        if not name:
            return
        key = (kind, name, source)
        opened = int(self.last != key)
        moment = datetime.now()
        today = moment.date().isoformat()
        self.db.execute(
            """INSERT INTO usage VALUES (?,?,?,?,?,?,?)
    ON CONFLICT(day,hour,kind,name,source) DO UPDATE SET
    seconds=seconds+excluded.seconds,opens=opens+excluded.opens""",
            (today, moment.hour, *key, seconds, opened),
        )
        if self._usage_day == today:
            entry = self._usage_cache.setdefault((kind, name), [0.0, 0])
            entry[0] += seconds
            entry[1] += opened
        self.last = key
        self.dirty = True

    def stats(self, days, offset=0):
        end = date.today() - timedelta(days=days * offset)
        start = end - timedelta(days=days - 1)
        rows = self.db.execute(
            "SELECT kind,name,source,SUM(seconds),SUM(opens) FROM usage WHERE day BETWEEN ? AND ? GROUP BY kind,name,source ORDER BY SUM(seconds) DESC",
            (start.isoformat(), end.isoformat()),
        )
        groups = {}
        for k, n, b, t, o in rows:
            row = groups.setdefault(
                (k, n), dict(kind=k, name=n, seconds=0, opens=0, sources={})
            )
            row["seconds"] += t
            row["opens"] += o
            row["sources"][b] = round(t, 1)
        series = [0] * (24 if days == 1 else days)
        for d, h, t in self.db.execute(
            "SELECT day,hour,SUM(seconds) FROM usage WHERE day BETWEEN ? AND ? GROUP BY day,hour",
            (start.isoformat(), end.isoformat()),
        ):
            series[h if days == 1 else (date.fromisoformat(d) - start).days] += round(t, 1)
        return dict(
            rows=sorted(groups.values(), key=lambda x: -x["seconds"]),
            series=series,
            start=start.isoformat(),
            end=end.isoformat(),
        )
