"""Domaines transmis au garde selon la session et les limites."""

import unittest

from orbite.core import Engine


class Network(unittest.TestCase):
    def setUp(self):
        self.e = Engine(":memory:")
        self.addCleanup(self.e.db.close)

    def test_every_focus_blocks_social_networks(self):
        self.assertIsNone(self.e.network()["session"])
        self.e.apply("quickStart", dict(title="Code", mode="strict", resources=["ardia"]))
        s = self.e.network()["session"]
        for d in ("x.com", "youtu.be", "tiktok.com", "threads.net"):
            self.assertIn(d, s["domains"])
        self.assertNotIn("whatsapp.com", s["domains"])
        with self.assertRaises(ValueError):
            self.e.apply("exception", dict(target="www.x.com", reason="envie", minutes=5))

    def test_network_chosen_for_the_task_stays_open(self):
        self.e.apply(
            "quickStart",
            dict(title="Cours", mode="strict", resources=["https://youtu.be/ABC"]),
        )
        names = self.e.network()["session"]["domains"]
        self.assertNotIn("youtube.com", names)
        self.assertIn("x.com", names)

    def test_creator_pages_stay_open(self):
        self.e.apply("quickStart", dict(presetId="preset-nosocial"))
        self.assertIn("studio.youtube.com", self.e.network()["session"]["allow"])

    def test_bar_timer_needs_no_review(self):
        for _ in range(2):
            self.e.apply(
                "quickStart", dict(presetId="preset-nosocial", minutes=25, quick=True)
            )
            self.e.tick(self.e.live["until"])
            self.assertIsNone(self.e.s["session"])
        self.assertEqual(self.e.s["history"][0]["result"], "done")

    def test_hold_reaches_the_whole_computer(self):
        self.e.apply("socialHold", dict(minutes=60))
        self.assertIn("x.com", self.e.network()["soft"])
        self.e.apply("socialHold", dict(off=True))
        self.assertEqual(self.e.network()["soft"], {})


if __name__ == "__main__":
    unittest.main()
