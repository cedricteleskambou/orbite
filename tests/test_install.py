"""Never contact the live user manager or change desktop settings in this test."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/install.py"


@unittest.skipIf(os.getuid() == 0, "User installer requires a regular account")
class Install(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.cfg = self.home / ".config"
        self.data = self.home / ".local/share"
        self.env = {
            "HOME": tmp.name,
            "PATH": tmp.name,
            "XDG_DATA_HOME": str(self.data),
            "XDG_CONFIG_HOME": str(self.cfg),
            "LANG": "C.UTF-8",
        }
        cmd = self.home / "systemctl"
        cmd.write_text('#!/bin/sh\necho "$@" >> "$HOME/events"\n')
        cmd.chmod(0o700)
        self.lua = self.cfg / "hypr/bindings.lua"
        self.lua.parent.mkdir(parents=True)
        self.before = "-- initial settings\n"
        self.lua.write_text(self.before)
        (self.cfg / "zen").mkdir()
        (self.cfg / "chromium").mkdir()
        self.unit = self.cfg / "systemd/user/orbite.service"

    def command(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            env=self.env,
            cwd=self.home,
            text=True,
            capture_output=True,
            timeout=10,
        )

    def test_idempotent_and_reversible(self):
        for _ in range(2):
            proc = self.command("--shortcut", "--widget")
            self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.lua.read_text().count("SUPER + CTRL + SHIFT + O"), 1)
        self.assertNotIn("\n#", self.lua.read_text())
        self.assertTrue((self.data / "applications/orbite.desktop").exists())
        self.assertTrue(self.unit.exists())
        self.assertTrue((self.home / ".local/bin/orbite").is_file())
        manifest = self.home / ".mozilla/native-messaging-hosts/io.orbite.bridge.json"
        self.assertIn(
            "orbite@local.invalid", json.loads(manifest.read_text())["allowed_extensions"]
        )
        bridge = self.cfg / "chromium/NativeMessagingHosts/io.orbite.bridge.json"
        self.assertEqual(
            json.loads(bridge.read_text())["path"], str(ROOT / "bin/orbite-native")
        )
        data = self.data / "orbite/history.sqlite3"
        data.write_text("preserve this")
        self.assertEqual(self.command("--remove").returncode, 0)
        self.assertEqual(data.read_text(), "preserve this")
        self.assertFalse(self.unit.exists())
        self.assertFalse(bridge.exists())
        self.assertEqual(self.lua.read_text(), self.before)

    def test_foreign_service_not_touched(self):
        self.unit.parent.mkdir(parents=True)
        self.unit.write_text("foreign")
        self.command()
        self.command("--remove")
        self.assertEqual(self.unit.read_text(), "foreign")
        events = self.home / "events"
        if events.exists():
            self.assertNotIn("orbite.service", events.read_text())

    def test_broken_marker_never_loses_user_lines(self):
        self.command("--shortcut")
        data = self.lua.read_text().rstrip().splitlines()
        self.lua.write_text("\n".join(data[:-1]) + "\n-- keep this line\n")
        self.command("--remove")
        self.assertIn("-- keep this line", self.lua.read_text())
