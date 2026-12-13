import base64
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from orbite import icons
from orbite.core import Engine
from orbite.desktop import Desktop

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
ROOT = Path(__file__).resolve().parent.parent


class Profiles(unittest.TestCase):
    def setUp(self):
        self.e = Engine(":memory:")
        self.addCleanup(self.e.db.close)
        with patch.dict("os.environ", {"WAYLAND_DISPLAY": ""}):
            self.d = Desktop(self.e)
        self.d.status = lambda: None
        self.d.protect = lambda: None
        self.e.apply("settings", dict(tracking=True))

    def visit(self, instance, pids):
        self.d.tabs.clear()
        self.d.browser(
            dict(instance=instance, browser="Zen", url="https://youtube.com/", focused=True, pids=pids)
        )
        with patch("orbite.desktop.hypr", return_value={"class": "zen", "pid": 50}):
            self.d.tick(1)

    def test_profiles_are_distinct_and_private(self):
        self.visit("random-one", [50, 40])
        self.visit("random-two", [60, 50])
        row = self.e.stats(1)["rows"][0]
        self.assertEqual(row["name"], "youtube.com")
        self.assertEqual(set(row["sources"]), {"Zen", "Zen 2"})
        self.assertEqual(row["opens"], 2)
        stored = repr(self.e.s["browser_profiles"])
        self.assertNotIn("random", stored)

    def test_wrapper_pid_in_chain_matches(self):
        # La fenêtre appartient à un processus intermédiaire, pas au plus haut ancêtre.
        self.visit("one", [70, 50, 30])
        self.assertEqual(self.e.stats(1)["rows"][0]["kind"], "site")


class Icons(unittest.TestCase):
    def setUp(self):
        icons._cache.clear()
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        h = Path(self.home.name)
        gecko = h / ".zen/abc.Default"
        gecko.mkdir(parents=True)
        db = sqlite3.connect(gecko / "favicons.sqlite")
        db.execute("CREATE TABLE moz_icons(icon_url TEXT, width INTEGER, data BLOB)")
        db.execute("CREATE TABLE moz_pages_w_icons(page_url TEXT)")
        db.execute("INSERT INTO moz_icons VALUES('https://www.youtube.com/favicon.ico', 32, ?)", (PNG,))
        db.execute("INSERT INTO moz_pages_w_icons VALUES('https://www.youtube.com/watch?v=private')")
        db.commit()
        db.close()
        self.db = gecko / "favicons.sqlite"
        self.env = patch.dict("os.environ", {"HOME": str(h), "XDG_CONFIG_HOME": str(h / ".config")})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_site_icon_from_local_cache_without_writes(self):
        before = sorted(p.name for p in self.db.parent.iterdir())
        stamp = self.db.stat().st_mtime_ns
        out = icons.lookup([["site", "youtube.com"], ["site", "example.org"]])
        self.assertTrue(out["site:youtube.com"].startswith("data:image/png;base64,"))
        self.assertIsNone(out["site:example.org"])
        self.assertEqual(sorted(p.name for p in self.db.parent.iterdir()), before)
        self.assertEqual(self.db.stat().st_mtime_ns, stamp)

    def test_rejects_bad_input_and_non_images(self):
        self.assertEqual(icons.lookup("x"), {})
        self.assertEqual(icons.lookup([["site", "a/../b"], ["exec", "x"], [1, 2]]), {})
        self.assertIsNone(icons.data_uri(b"<html><script>1</script>"))
        self.assertIsNone(icons.data_uri(b"\x89PNG\r\n\x1a\n" + b"0" * icons.MAX_BYTES))
        self.assertEqual(icons.data_uri(b"<svg xmlns='http://www.w3.org/2000/svg'/>")[:26], "data:image/svg+xml;base64,")

    def test_no_network_in_icon_module(self):
        src = (ROOT / "orbite/icons.py").read_text()
        for word in ("urllib.request", "http.client", "socket", "requests", "places.sqlite", "History"):
            self.assertNotIn(word, src)

    def test_zen_config_dir_favicon_found(self):
        icons._cache.clear()
        h = Path(self.home.name)
        cfg_zen = h / ".config/zen/xyz.Default"
        cfg_zen.mkdir(parents=True)
        db = sqlite3.connect(cfg_zen / "favicons.sqlite")
        db.execute("CREATE TABLE moz_icons(icon_url TEXT, width INTEGER, data BLOB)")
        db.execute("INSERT INTO moz_icons VALUES('https://chatgpt.com/favicon.ico', 32, ?)", (PNG,))
        db.commit()
        db.close()
        out = icons.lookup_sites(["chatgpt.com"])
        self.assertTrue(out["site:chatgpt.com"].startswith("data:image/png;base64,"))


class Extensions(unittest.TestCase):
    def test_youtube_uses_promises(self):
        for d in ("chromium", "firefox"):
            src = (ROOT / f"extensions/{d}/youtube.js").read_text()
            self.assertNotIn("lastError", src)
            self.assertIn("Promise.resolve(api.runtime.sendMessage(msg))", src)

    def test_brave_detected_from_brands(self):
        src = (ROOT / "extensions/chromium/background.js").read_text()
        self.assertIn("/Brave/.test(brands)", src)


if __name__ == "__main__":
    unittest.main()
