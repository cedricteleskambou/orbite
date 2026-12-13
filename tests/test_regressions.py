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

    def test_system_portal_exempt_in_focus(self):
        task = self.e.apply("task", dict(title="ChatGPT", minutes=50, resources=["chatgpt"]))
        self.e.apply("start", dict(id=task["id"]))
        protected = []
        self.d.protect = lambda: protected.append(True)
        with patch("orbite.desktop.hypr", return_value={"class": "xdg-desktop-portal-gtk", "pid": 77}):
            self.d.tick(1)
        self.assertFalse(protected)

    def test_subdomain_exclusion_and_blacklist_mode(self):
        self.e.apply("limit", dict(target="youtube.com", kind="hold", value=60, exclude=["studio.youtube.com"]))
        self.assertTrue(self.e.blocked("site", "https://www.youtube.com/watch?v=123"))
        self.assertFalse(self.e.blocked("site", "https://studio.youtube.com/channel/1"))
        self.e.apply("quickStart", dict(presetId="preset-nosocial"))
        self.assertTrue(self.e.blocked("site", "https://x.com/home"))
        self.assertFalse(self.e.blocked("site", "https://chatgpt.com/c/123"))
        self.assertFalse(self.e.blocked("site", "https://studio.youtube.com/channel/1"))

    def test_bridge_stays_connected_and_blocks_incognito(self):
        self.e.apply("quickStart", dict(presetId="preset-chatgpt"))
        self.d.browser(dict(instance="p1", browser="Chromium", hello=True, pids=[500]))
        self.assertIn("Chromium", self.d.connected_browsers())
        # Fenêtre privée bloquée pendant la session
        protected = []
        self.d.protect = lambda: protected.append(True)
        self.d.browser(dict(instance="p1", browser="Chromium", hidden=True, pids=[500]))
        with patch("orbite.desktop.hypr", return_value={"class": "chromium", "pid": 500}):
            self.d.tick(1)
        self.assertTrue(protected)

    def test_protect_prefers_task_window(self):
        self.e.apply("quickStart", dict(presetId="preset-chatgpt"))
        clients = [
            {"class": "orbite", "address": "0x111"},
            {"class": "chatgpt", "address": "0x222"},
        ]
        dispatched = []
        with patch.dict("os.environ", {"WAYLAND_DISPLAY": ""}):
            d = Desktop(self.e)
        d.close_events()
        d.status = lambda: None
        with (
            patch("orbite.desktop.hypr", return_value=clients),
            patch("orbite.desktop.dispatch", side_effect=lambda code: dispatched.append(code)),
        ):
            d.protect()
        self.assertEqual(dispatched, ['focus({window="address:0x222"})'])

    def test_policy_export_for_extension(self):
        self.e.apply("quickStart", dict(presetId="preset-chatgpt"))
        pol = self.e.policy()
        self.assertTrue(pol["session"])
        self.assertEqual(pol["mode"], "strict")
        self.assertIn("chatgpt.com", pol["allowed_sites"])

    def test_social_hold_toggle(self):
        self.e.apply("socialHold", dict(minutes=60))
        self.assertTrue(self.e.blocked("site", "https://x.com/home"))
        self.assertFalse(self.e.blocked("site", "https://studio.youtube.com/"))
        self.e.apply("socialHold", dict(off=True))
        self.assertFalse(self.e.blocked("site", "https://x.com/home"))
