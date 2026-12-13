"""Local rules and activity ledger. No Hyprland or GUI imports."""

import json
import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

DEFAULTS = dict(
    tracking=False, quiet=False, workspace=False, morning=False, model="", idle=True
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
        u = urlsplit(s)
        if not hostname(s) or u.scheme not in ("http", "https") or " " in s:
            raise ValueError("Lien non valide.")
        _ = u.port
        return s
    if not re.fullmatch(r"[\w.+@:-]+", s):
        raise ValueError("Utiliser une classe, un domaine ou une URL complète.")
    return s.lower().removeprefix("www.")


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
        name = hostname(rule)
        return bool(
            name
            and ("." in rule or rule == "localhost")
            and (h == name or h.endswith("." + name))
        )
    try:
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
            pending_restore={},
            morning_day="",
        )
        if row:
            self.s.update(json.loads(row[0]))
        self.s["settings"] = {**DEFAULTS, **self.s["settings"]}
        self.last = None
        self.last_block = ("", 0)
        self.dirty = False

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
        pending = self.s["limits"]
        keep = [x for x in pending if not x.get("until") or now < x["until"]]
        if keep != pending:
            self.s["limits"] = keep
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
        self.save()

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
        elif action == "task":
            values = p.get("resources", [])
            if not isinstance(values, list) or len(values) > 60:
                raise ValueError("Maximum 60 ressources.")
            resources = list(dict.fromkeys(resource(x) for x in values))
            when = date.fromisoformat(p.get("day", day())).isoformat()
            fields = dict(
                title=clean(p["title"]),
                goal=clean(p.get("goal", ""), 300, True),
                project=clean(p.get("project", ""), 60, True),
                minutes=number(p["minutes"], 1, 480),
                resources=resources,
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
            s["session"] = dict(
                **{k: t[k] for k in ("title", "project", "goal", "minutes", "resources")},
                task=t["id"],
                started=now,
                until=now + t["minutes"] * 60,
                status="running",
                attempts=0,
                extras=[],
                id=uid(),
            )
        elif action == "pause" and r and r["status"] == "running":
            r.update(status="paused", left=max(0, r["until"] - now), pauseAt=now)
        elif action == "resume" and r and r["status"] == "paused":
            r.update(status="running", until=now + r["left"])
        elif action == "stop":
            self.finish(clean(p.get("reason", "Arrêt anticipé")), now)
        elif action == "review" and s["session"] and not r:
            rec = s["session"]
            if p["result"] not in ["done", "partial", "retry"]:
                raise ValueError("Résultat non valide.")
            rec["result"] = p["result"]
            lookup(s["tasks"], rec["task"])["done"] = rec["result"] == "done"
            s["history"].insert(0, rec)
            s["session"] = None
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
            r["extras"].append(
                dict(
                    target=resource(p["target"]),
                    reason=clean(p["reason"]),
                    until=now + 60 * number(p["minutes"], 1, 30),
                )
            )
        elif action == "limit":
            kind = p["kind"]
            if kind not in ("minutes", "opens", "hold"):
                raise ValueError("Unité inconnue.")
            v = number(p["value"], 1, 1440)
            target = resource(p["target"])
            if "://" in target:
                target = hostname(target)
            s["limits"] = [x for x in s["limits"] if (x["target"], x["kind"]) != (target, kind)]
            s["limits"].append(
                dict(
                    id=uid(),
                    target=target,
                    kind=kind,
                    value=v,
                    until=now + v * 60 if kind == "hold" else 0,
                )
            )
        elif action == "removeLimit":
            s["limits"].remove(lookup(s["limits"], p["id"]))
        elif action == "clearUsage" and not r:
            self.db.execute("DELETE FROM usage")
            self.last = None
            s["log"] = []
        else:
            raise ValueError("Action indisponible dans cet état.")
        self.save()
        return result

    def blocked(self, kind, target, source=None, session=True):
        """source distinguishes browsers for the opens cap; session=False checks explicit limits only."""
        if not target:
            return ""
        name = hostname(target) if kind == "site" else target
        current = self.last is not None and (
            self.last == (kind, name, source)
            if source is not None
            else self.last[:2] == (kind, name)
        )
        for x in self.s["limits"]:
            if not matches(x["target"], kind, target):
                continue
            if x["kind"] == "hold":
                if x["until"] > time.time():
                    return "Blocage temporaire"
                continue
            if not self.s["settings"]["tracking"]:
                continue
            rows = self.db.execute(
                "SELECT name,SUM(seconds),SUM(opens) FROM usage WHERE day=? AND kind=? GROUP BY name",
                (day(), kind),
            )
            used = sum(
                (sec / 60 if x["kind"] == "minutes" else count)
                for name, sec, count in rows
                if matches(x["target"], kind, name)
            )
            if x["kind"] == "opens" and current:
                continue
            if used >= x["value"]:
                return "Limite quotidienne"
        if session and self.live:
            rules = self.live["resources"] + [
                x["target"] for x in self.live["extras"] if time.time() < x["until"]
            ]
            if not any(matches(k, kind, target) for k in rules):
                return "Hors de la tâche"
        return ""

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
        moment = datetime.now()
        self.db.execute(
            """INSERT INTO usage VALUES (?,?,?,?,?,?,?)
    ON CONFLICT(day,hour,kind,name,source) DO UPDATE SET
    seconds=seconds+excluded.seconds,opens=opens+excluded.opens""",
            (moment.date().isoformat(), moment.hour, *key, seconds, int(self.last != key)),
        )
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
