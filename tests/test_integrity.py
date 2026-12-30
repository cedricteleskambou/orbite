"""Intégrité du pont natif et des deux modules navigateur (sans réseau, sans profil)."""

import base64
import hashlib
import importlib.util
import json
import tempfile
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "extensions"
PERMS = {"nativeMessaging", "tabs", "storage", "alarms"}
PRIVATE = re.compile(
    r"https?://|wss?://|file://|localhost|127\.\d|192\.168\.|\b10\.\d+\.\d+|@gmail|/home/|/Users/"
)


def load_installer():
    spec = importlib.util.spec_from_file_location("orbite_install", ROOT / "scripts/install.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # aucun effet de bord à l'import
    return mod


def manifest(kind):
    return json.loads((EXT / kind / "manifest.json").read_text())


class ExtensionManifests(unittest.TestCase):
    def test_minimal_permissions(self):
        for kind in ("chromium", "firefox"):
            m = manifest(kind)
            self.assertEqual(m["manifest_version"], 3, kind)
            self.assertEqual(set(m["permissions"]), PERMS, kind)
            self.assertEqual(m["host_permissions"], ["*://*.youtube.com/*"], kind)
            self.assertEqual(m.get("incognito"), "not_allowed", kind)
            self.assertNotIn("optional_permissions", m, kind)
            self.assertNotIn("externally_connectable", m, kind)
            self.assertNotIn("<all_urls>", json.dumps(m), kind)

    def test_same_version_and_scripts_exist(self):
        a, b = manifest("chromium"), manifest("firefox")
        self.assertEqual(a["version"], b["version"])
        for kind, m in (("chromium", a), ("firefox", b)):
            bg = m["background"].get("service_worker") or m["background"]["scripts"][0]
            self.assertTrue((EXT / kind / bg).is_file(), bg)
            for cs in m["content_scripts"]:
                for f in cs.get("js", []) + cs.get("css", []):
                    self.assertTrue((EXT / kind / f).is_file(), f)

    def test_chromium_id_matches_key(self):
        der = base64.b64decode(manifest("chromium")["key"])
        ident = "".join(
            chr(ord("a") + int(c, 16)) for c in hashlib.sha256(der).hexdigest()[:32]
        )
        self.assertEqual(ident, load_installer().CHROMIUM_ID)

    def test_gecko_id_matches_installer(self):
        gecko = manifest("firefox")["browser_specific_settings"]["gecko"]["id"]
        self.assertEqual(gecko, load_installer().GECKO_ID)

    def test_no_private_urls_or_identifiers(self):
        for path in list(EXT.rglob("*")) + list((ROOT / "bin").iterdir()):
            if path.is_file():
                text = path.read_text(errors="replace")
                text = text.replace("*://*.youtube.com/*", "")
                self.assertIsNone(PRIVATE.search(text), path)


class NativeBridge(unittest.TestCase):
    def setUp(self):
        self.inst = load_installer()

    def test_host_manifests_are_strict(self):
        # Le résultat ne dépend pas du garde éventuellement installé sur cet ordinateur.
        id_file = tempfile.NamedTemporaryFile("w")
        self.addCleanup(id_file.close)
        self.inst.MANAGED_ID = Path(id_file.name)
        id_file.write("a" * 32)
        id_file.flush()
        self.assertEqual(
            json.loads(self.inst.native_manifest("chromium"))["allowed_origins"],
            [f"chrome-extension://{i}/" for i in (self.inst.CHROMIUM_ID, "a" * 32)],
        )
        self.inst.MANAGED_ID = Path("/inexistant")
        chromium = json.loads(self.inst.native_manifest("chromium"))
        gecko = json.loads(self.inst.native_manifest("gecko"))
        for m in (chromium, gecko):
            self.assertEqual(m["name"], "io.orbite.bridge")
            self.assertRegex(m["name"], r"^[a-z0-9_]+(\.[a-z0-9_]+)*$")
            self.assertEqual(m["type"], "stdio")
            self.assertTrue(Path(m["path"]).is_absolute())
            self.assertEqual(Path(m["path"]), ROOT / "bin/orbite-native")
        self.assertEqual(
            chromium["allowed_origins"], [f"chrome-extension://{self.inst.CHROMIUM_ID}/"]
        )
        self.assertNotIn("allowed_extensions", chromium)
        self.assertEqual(gecko["allowed_extensions"], [self.inst.GECKO_ID])
        self.assertNotIn("allowed_origins", gecko)
        self.assertNotIn("*", json.dumps(chromium) + json.dumps(gecko))

    def test_bridge_executables(self):
        for name in ("orbite", "orbite-native"):
            path = ROOT / "bin" / name
            self.assertTrue(os.access(path, os.X_OK), name)
            self.assertFalse(path.stat().st_mode & 0o022, f"{name} inscriptible par d'autres")

    def test_service_bound_to_graphical_session_without_ordering_cycle(self):
        unit = self.inst.service_unit()
        self.assertIn("PartOf=graphical-session.target", unit)
        self.assertIn("After=graphical-session.target", unit)
        self.assertIn("WantedBy=graphical-session.target", unit)


if __name__ == "__main__":
    unittest.main()
