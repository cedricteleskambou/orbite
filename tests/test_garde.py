"""Règles du verrou système et leur traduction, sans toucher au réseau."""

import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "garde"))
import garde


class HardLock(unittest.TestCase):
    def setUp(self):
        self.k = garde.Lock()
        self.k.apply(
            "lock",
            dict(domains=["x.com", "youtube.com"], allow=["studio.youtube.com"], until=5000),
            1000,
        )

    def test_never_shrinks(self):
        self.k.apply("lock", dict(domains=["reddit.com"], allow=["m.x.com"], until=1100), 1001)
        blocked, allow = self.k.effective(4999)
        self.assertEqual(blocked, ("reddit.com", "x.com", "youtube.com"))
        self.assertNotIn("m.x.com", allow)
        self.assertEqual(self.k.effective(5000), ((), ()))

    def test_release_waits(self):
        self.assertEqual(self.k.apply("release", {}, 2000)["release"], 2600)
        self.k.apply("release", {}, 2300)
        self.assertTrue(self.k.effective(2599)[0])
        self.k.apply("keep", {}, 2599)
        self.assertTrue(self.k.effective(2700)[0])
        self.k.apply("release", {}, 2700)
        self.assertFalse(self.k.effective(3300)[0])

    def test_soft_rules_do_not_open_the_lock(self):
        self.k.apply("soft", dict(rules={"x.com": 9000}, allow=["m.x.com"]), 1001)
        self.assertNotIn("m.x.com", self.k.effective(1002)[1])
        self.k.apply("soft", dict(rules={}), 1003)
        self.assertIn("x.com", self.k.effective(1004)[0])

    def test_rejects_bad_input(self):
        for bad in ("com", "x.com\n-A", 'x.com"', "*.x.com", "localhost"):
            with self.assertRaises(ValueError):
                self.k.apply("lock", dict(domains=[bad], until=9000), 1001)
        self.k.apply("lock", dict(domains=["x.com"], until=1e12), 1001)
        self.assertLessEqual(self.k.s["until"], 1001 + garde.MAX_LOCK)

    def test_dns_refusal(self):
        q = b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x01x\x03com\x00\x00\x01\x00\x01"
        r = garde.refusal(q)
        self.assertEqual(r[:2], q[:2])
        self.assertEqual(struct.unpack("!H", r[2:4])[0] & 0x800F, 0x8003)
        self.assertEqual(garde.refusal(q[:20]), b"")


if __name__ == "__main__":
    unittest.main()
