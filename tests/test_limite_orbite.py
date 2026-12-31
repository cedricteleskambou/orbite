"""Limite quotidienne vue par Orbite : règles des navigateurs et sites affichés."""

import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "garde"), str(ROOT)]
import limite

from orbite import desktop
from orbite.core import Engine

T = 1_800_000_000.0  # un instant fixe, en début de journée universelle
T -= T % 86400 - 3600
DAY = 86400


def spend(d, now, nets, seconds=limite.LIMIT):
    for _ in range(int(seconds // 5)):
        d.add(nets, 5, now, 0)


class Witness(unittest.TestCase):
    def test_engine_policy(self):
        e = Engine(":memory:")
        self.addCleanup(e.db.close)
        d = limite.Daily()
        spend(d, T, {"youtube.com"})
        e.daily = json.loads(json.dumps(d.status(T)))
        reason = e.blocked("site", "https://www.youtube.com/watch?v=a")
        self.assertIn("15 min", reason)
        self.assertEqual(e.blocked("site", "https://studio.youtube.com/"), "")
        self.assertEqual(e.blocked("site", "https://x.com/"), "")
        rules = e.policy()["blocked_sites"]
        rule = next(r for r in rules if r["rule"] == "youtu.be")
        self.assertEqual(rule["reason"], reason)
        self.assertIn("studio.youtube.com", rule["exclude"])

    def test_desktop_witness(self):
        d = desktop.Desktop.__new__(desktop.Desktop)
        d.idle, d.tabs = False, {}
        rows = desktop.shown(
            [
                dict(host="x.com", title="Fil X"),
                dict(host="reddit.com", title="Cache"),
                dict(host="youtube.com", title="Musique", audible=True),
            ]
        )
        answers = dict(
            monitors=[dict(activeWorkspace=dict(id=1), specialWorkspace=dict(id=0))],
            clients=[
                {"class": "zen", "title": "Fil X - Zen", "pid": 5, "workspace": dict(id=1)},
                {"class": "zen", "title": "Cache - Zen", "pid": 5, "workspace": dict(id=2)},
                {"class": "foot", "title": "Cache", "pid": 6, "workspace": dict(id=1)},
            ],
            activewindow={"class": "zen", "pid": 5},
        )
        with mock.patch.object(desktop, "hypr", answers.get):
            d.shown = {"a": (time.monotonic(), (5,), rows, 2)}
            seen = d.witness()
            self.assertEqual(seen["hosts"], ["x.com", "youtube.com"])
            self.assertEqual(seen["blind"], [5], "fenêtre privée au premier plan")
            d.tabs = {"a": (time.monotonic(), "Zen", "https://x.com/", {5}, True, "Zen")}
            self.assertEqual(d.witness()["blind"], [])
            d.shown["a"] = (time.monotonic(), (5,), rows, 1)
            self.assertEqual(d.witness()["blind"], [5], "une fenêtre privée de plus")
            robot = desktop.shown([dict(host="tiktok.com", focused=True, audible=True)])
            d.shown["b"] = (time.monotonic(), (77,), robot, 1)
            self.assertNotIn("tiktok.com", d.witness()["hosts"], "navigateur sans fenêtre")
            d.idle = True
            self.assertEqual(d.witness(), dict(hosts=["youtube.com"], blind=[]))


if __name__ == "__main__":
    unittest.main()
