import unittest
from unittest.mock import patch

from orbite.core import Engine
from orbite.desktop import Desktop


class Regression(unittest.TestCase):
    def setUp(self):
        self.e = Engine(":memory:")
        self.addCleanup(self.e.db.close)
        with patch.dict("os.environ", {"WAYLAND_DISPLAY": ""}):
            self.d = Desktop(self.e)
        self.d.status = lambda: None
        self.d.protect = lambda: None

    def test_only_one_priority_per_day(self):
        t = self.e.apply("task", dict(title="First", priority=True, minutes=120))
        u = self.e.apply("task", dict(title="Second", priority=True, minutes=60))
        self.assertFalse(t["priority"])
        self.assertTrue(u["priority"])
        self.assertEqual(len(self.e.s["tasks"]), 2)

    def test_open_count_includes_browser_change(self):
        self.e.apply("settings", dict(tracking=True))
        self.e.apply("limit", dict(target="example.org", kind="opens", value=1))
        url = "https://example.org/"
        self.e.observe("site", url, "Zen", 1)
        other = self.d.browser(dict(instance="two", browser="Chrome", url=url, focused=True))
        self.assertTrue(other["blocked"])

    def test_explicit_app_hold_first(self):
        self.e.apply("settings", dict(tracking=True))
        self.e.apply("limit", dict(target="zen", kind="hold", value=30))
        self.d.browser(
            dict(
                instance="one", browser="Zen", url="https://example.org/", focused=True, pid=99
            )
        )
        with patch("orbite.desktop.hypr", return_value={"class": "zen", "pid": 99}):
            self.d.tick(1)
        self.assertFalse(self.e.stats(1)["rows"])

    def test_failed_window_restore_retains_state(self):
        self.e.s["pending_restore"] = {"before": 1, "dest": 9, "windows": [["0x456", 1, 22]]}
        win = {"address": "0x456", "workspace": {"id": 9}, "pid": 22}
        with (
            patch("orbite.desktop.hypr", return_value=[win]),
            patch("orbite.desktop.dispatch", return_value=""),
        ):
            self.d.restore()
        self.assertTrue(self.e.s["pending_restore"].get("windows"))

    def test_no_log_when_tracking_disabled(self):
        self.e.apply("limit", dict(target="example.org", kind="hold", value=5))
        self.d.browser(
            dict(
                instance="one",
                browser="Zen",
                url="https://sub.example.org/",
                focused=True,
                pid=99,
            )
        )
        self.e.save()
        self.assertNotIn(
            "sub.example.org", self.e.db.execute("select data from state").fetchone()[0]
        )

    def test_first_task_invalid_does_not_damage_store(self):
        with self.assertRaises(ValueError):
            self.e.apply("task", dict(title=" ", priority=True, minutes=120))
        self.assertEqual(self.e.s["tasks"], [])

    def test_session_expiry(self):
        task = self.e.apply("task", dict(title="test", minutes=1))
        self.e.apply("start", dict(id=task["id"]))
        self.e.tick(self.e.live["until"] + 10)
        self.assertIsNone(self.e.live)
        self.assertEqual(self.e.s["session"]["elapsed"], 60)
        self.assertFalse(self.e.blocked("app", "test"))

    def test_inactive_period_not_counted(self):
        self.e.apply("settings", dict(tracking=True))
        self.d.idle = True
        with patch("orbite.desktop.hypr", return_value={"class": "writer", "pid": 102}):
            self.d.tick(1)
        self.assertFalse(self.e.stats(1)["rows"])
