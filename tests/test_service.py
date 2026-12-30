"""Exercise actual Unix IPC and native messaging without touching a desktop."""

import json
import socket
import struct
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "bin/orbite"


class LocalService(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(
            HOME=tmp.name,
            XDG_DATA_HOME=tmp.name + "/data",
            XDG_RUNTIME_DIR=tmp.name,
            PATH="/usr/bin:/bin",
        )
        self.sock = self.root / "orbite/control"
        self.start()

    def start(self):
        self.proc = subprocess.Popen([CLI, "service"], cwd=self.root, env=self.env)
        self.addCleanup(self.stop)
        for _ in range(100):
            if self.sock.exists():
                return
            time.sleep(0.04)
        self.fail("service failed to start")

    def stop(self):
        self.proc.terminate()
        self.proc.wait(timeout=5)

    def call(self, op, **args):
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(4)
            client.connect(str(self.sock))
            client.sendall(json.dumps([op, args]).encode() + b"\n")
            with client.makefile("rb") as stream:
                resp = json.loads(stream.readline())
        self.assertNotIn("error", resp)
        return resp["ok"]

    def test_privacy_and_recovery(self):
        self.assertEqual(self.sock.stat().st_mode & 0o077, 0)
        self.assertFalse(self.call("state")["settings"]["tracking"])
        t = self.call("task", title="Plan", minutes=30, resources=["writer"])
        self.call("start", id=t["id"])
        self.call("pause")
        self.call("note", text="Relire le chapitre")
        self.stop()
        self.start()
        state = self.call("state")
        self.assertEqual(state["session"]["status"], "paused")
        self.assertEqual(state["notes"][0]["text"], "Relire le chapitre")
        self.call("resume")
        self.call("stop")
        self.stop()
        self.start()
        state = self.call("state")
        self.assertEqual(state["session"]["status"], "running")
        self.assertGreater(state["session"]["stopAt"], time.time() + 590)
        self.assertFalse(state["guard"])
        self.call("keepGoing")
        self.assertNotIn("stopAt", self.call("state")["session"])

    def test_native_transport(self):
        self.call("limit", target="example.org", kind="hold", value=60)

        def site(url):
            payload = json.dumps(
                dict(browser="Chromium", instance="test", url=url, focused=True)
            ).encode()
            data = subprocess.check_output(
                [ROOT / "bin/orbite-native"],
                env=self.env,
                input=struct.pack("=I", len(payload)) + payload,
                timeout=5,
            )
            self.assertEqual(len(data) - 4, struct.unpack("=I", data[:4])[0])
            return json.loads(data[4:])

        self.assertTrue(site("https://www.example.org/a?x=secret-marker")["blocked"])
        self.assertFalse(site("https://example.org.invalid")["blocked"])
        self.assertNotIn("secret-marker", str(self.call("state")))
        self.stop()
        self.assertNotIn(
            b"secret-marker", (self.root / "data/orbite/history.sqlite3").read_bytes()
        )


if __name__ == "__main__":
    unittest.main()
