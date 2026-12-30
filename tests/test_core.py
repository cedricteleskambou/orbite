import unittest

from orbite.core import Engine, allows, suggestions


class Rules(unittest.TestCase):
    def setUp(self):
        self.e = Engine(":memory:")
        self.addCleanup(self.e.db.close)
        self.e.apply("settings", {"tracking": True})
        self.t = self.e.apply(
            "task",
            dict(
                title="Chapitre 2",
                goal="Terminer",
                minutes=90,
                resources=["writer", "scholar.google.com"],
            ),
        )

    def start(self):
        self.e.apply("start", {"id": self.t["id"]})

    def test_host_boundary(self):
        self.assertTrue(allows("example.org", "https://www.example.org/test"))
        self.assertFalse(allows("example.org", "https://example.org.false.com"))
        self.assertFalse(allows("https://example.org/a", "https://example.org/b"))
        self.assertTrue(
            allows("https://youtu.be/ABC", "https://www.youtube.com/watch?v=ABC&t=8")
        )
        self.assertFalse(allows("https://youtu.be/ABC", "https://www.youtube.com/watch?v=DEF"))

    def test_lifecycle(self):
        self.start()
        self.assertTrue(self.e.blocked("app", "codex"))
        self.assertFalse(self.e.blocked("app", "writer"))
        self.e.apply("pause", {})
        self.assertTrue(self.e.blocked("site", "https://youtube.com"))
        self.assertFalse(self.e.blocked("site", "https://scholar.google.com/a"))
        with self.assertRaises(ValueError):
            self.start()
        self.e.apply("resume", {})
        at = self.e.apply("stop", {"reason": "urgence"})
        self.assertTrue(self.e.blocked("app", "codex"))
        self.e.apply("keepGoing", {})
        self.e.tick(at + 1)
        self.assertTrue(self.e.live)
        at = self.e.apply("stop", {"reason": "urgence"})
        self.assertEqual(self.e.apply("stop", {}), at)
        self.e.tick(at - 1)
        self.assertTrue(self.e.live)
        self.e.tick(at)
        self.assertEqual(self.e.s["session"]["reason"], "urgence")
        self.assertFalse(self.e.blocked("app", "codex"))
        self.e.apply("review", {"result": "done"})
        self.assertTrue(self.t["done"])

    def test_same_site_across_browsers(self):
        self.e.apply("limit", dict(target="youtube.com", kind="minutes", value=1))
        for b in ["zen", "chromium"]:
            self.e.observe("site", "https://www.youtube.com/test?private=1", b, 30)
        self.assertTrue(self.e.blocked("site", "https://youtube.com"))
        self.assertNotIn("private", str(self.e.stats(1)))

    def test_local(self):
        self.assertIn("scholar.google.com", suggestions("rédiger une thèse"))
