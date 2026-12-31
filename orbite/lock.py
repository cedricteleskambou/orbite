"""Lien avec le garde système, qui étend le blocage à tout l'ordinateur."""

import json
import os
import socket
import time
from pathlib import Path

from .desktop import RUNTIME, command

GUARD = Path("/run/orbite-garde/control")
EVERY = 5


def reachable():
    # Un service de test, avec son propre dossier d'exécution, ne touche jamais au vrai garde.
    return RUNTIME == Path(f"/run/user/{os.getuid()}/orbite") and GUARD.is_socket()


def ask(op, p=None):
    with socket.socket(socket.AF_UNIX) as c:
        c.settimeout(1)
        c.connect(str(GUARD))
        c.sendall(json.dumps([op, p or {}]).encode() + b"\n")
        msg = json.loads(c.makefile("rb").readline() or b"{}")
    if "ok" not in msg:
        raise ValueError(msg.get("error", "Garde muet."))
    return msg["ok"]


class Guard:
    def __init__(self, engine):
        self.e = engine
        self.at = 0.0
        self.version = None
        self.live = None
        self.soft = {}
        self.ok = False
        self.told = {}

    def watch(self, desktop):
        """Chaque seconde : signale les réseaux affichés et relit le temps restant."""
        if not reachable():
            self.e.daily = {}
            return
        try:
            self.e.daily = ask("seen", desktop.witness()).get("daily", {})
        except (OSError, ValueError):
            return
        for n in self.e.daily.get("nets", []):
            left = self.e.daily["limit"] - n["used"]
            step = 2 if n["id"] in self.e.daily["blocked"] else 1 if left <= 120 else 0
            before, self.told[n["id"]] = self.told.get(n["id"], step), step
            if step > before:
                end = "terminé pour aujourd’hui, retour à minuit."
                text = f"{n['name']} : " + (end if step == 2 else "encore 2 min aujourd’hui.")
                command("notify-send", "-a", "Orbite", "Orbite", text)

    def sync(self, force=False):
        mono = time.monotonic()
        changed = self.version != self.e.policy_version
        if not (force or changed or mono - self.at >= EVERY):
            return
        self.at = mono
        if not reachable():
            self.ok = False
            return
        rules = self.e.network()
        try:
            if rules["session"]:
                ask("lock", rules["session"])
            if rules["soft"] or self.soft or self.version is None:
                ask("soft", dict(rules=rules["soft"], allow=rules["soft_allow"]))
                self.soft = rules["soft"]
            status = ask("status")
            r = self.e.live
            # L'arrêt demandé avant une coupure du garde est redemandé ici.
            if r and r.get("stopAt") and not status["release"]:
                ask("release")
            elif r and not r.get("stopAt") and status["release"]:
                ask("keep")
            self.version = self.e.policy_version
            self.ok = True
        except (OSError, ValueError):
            self.ok = False
