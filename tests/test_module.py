"""Paquets imposés aux navigateurs, écrits dans un dossier temporaire."""

import json
import shutil
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "garde"))
import module

from orbite.core import Engine
from orbite.desktop import family


@unittest.skipUnless(shutil.which("openssl"), "openssl absent")
class Packages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def build(self):
        module.main(
            ROOT / "extensions/chromium",
            self.root / "out",
            self.root / "key.pem",
            "/opt/orbite-native",
            self.root / "etc",
        )
        return (self.root / "out/identifiant").read_text()

    def test_same_identity_and_package_when_unchanged(self):
        ident = self.build()
        crx = (self.root / "out/orbite.crx").read_bytes()
        self.assertEqual(self.build(), ident)
        self.assertEqual((self.root / "out/orbite.crx").read_bytes(), crx)
        magic, version, size = struct.unpack("<4sII", crx[:12])
        self.assertEqual((magic, version), (b"Cr24", 3))
        self.assertEqual(crx[12 + size : 14 + size], b"PK")
        self.assertEqual((self.root / "key.pem").stat().st_mode & 0o077, 0)
        for name in module.FAMILIES:
            base = self.root / "etc" / name
            rule = json.loads((base / "policies/managed/orbite.json").read_text())
            self.assertTrue(rule["ExtensionInstallForcelist"][0].startswith(ident + ";"))
            host = json.loads(
                (base / "native-messaging-hosts/io.orbite.bridge.json").read_text()
            )
            self.assertEqual(host["allowed_origins"], [f"chrome-extension://{ident}/"])

    def test_zen_keeps_its_own_settings(self):
        app = self.root / "zen"
        (app / "distribution").mkdir(parents=True)
        (app / "distribution/policies.json").write_text(
            '{"policies": {"DisableAppUpdate": true}}'
        )
        module.zen(ROOT / "extensions/firefox", self.root, self.root / "etc", app)
        saved = json.loads((self.root / "etc/zen/policies/policies.json").read_text())
        self.assertTrue(saved["policies"]["DisableAppUpdate"])
        url = saved["policies"]["ExtensionSettings"][module.GECKO_ID]["install_url"]
        with zipfile.ZipFile(url.removeprefix("file://")) as z:
            self.assertIn("background.js", z.namelist())


class WholeBrowser(unittest.TestCase):
    def test_allowed_browser_still_blocks_social_networks(self):
        e = Engine(":memory:")
        self.addCleanup(e.db.close)
        self.assertEqual(family("ardia"), "Ardia")
        e.apply("quickStart", dict(title="Code", mode="strict", resources=["ardia"]))
        self.assertFalse(e.blocked("site", "https://example.org/", "Ardia"))
        self.assertTrue(e.blocked("site", "https://www.youtube.com/", "Ardia 2"))
        self.assertTrue(e.blocked("site", "https://example.org/", "Zen"))
        rules = [x["rule"] for x in e.policy("Ardia")["blocked_sites"]]
        self.assertIn("x.com", rules)
        self.assertEqual(e.policy("Ardia")["mode"], "blacklist")
        self.assertEqual(e.policy("Zen")["mode"], "strict")


if __name__ == "__main__":
    unittest.main()
