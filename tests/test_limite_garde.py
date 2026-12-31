"""Limite quotidienne appliquée par le garde : droits, pare-feu et trafic des navigateurs."""

import json
import os
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "garde"), str(ROOT)]
import garde
import limite


class Rights(unittest.TestCase):
    def setUp(self):
        self.d = limite.Daily()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "limite.json"

    def test_removal_allowed_during_opening(self):
        now = time.time()
        self.d.path = self.path
        for i in range(limite.CODES):
            self.d.code(now - (limite.CODES - 1 - i) * limite.GAP)
        with mock.patch.object(garde, "DAILY", self.path):
            self.assertEqual(garde.removable(), 0)

    def test_answer_requires_root_for_code(self):
        def call(request):
            a, b = socket.socketpair()
            with a, b:
                a.sendall(request + b"\n")
                garde.answer(garde.Lock(), self.d, b)
                return json.loads(a.makefile("rb").readline())

        if os.getuid() == 0:
            self.skipTest("lancé par root")
        with mock.patch.object(garde, "UID", os.getuid()):
            self.assertIn("error", call(b'["code", {}]'))
            self.assertEqual(self.d.s["codes"], [])
            self.assertIn("daily", call(b'["seen", {"hosts": ["x.com"]}]')["ok"])
            self.assertEqual(self.d.report[1], {"x.com"})


class Rules(unittest.TestCase):
    def test_lock_with_daily(self):
        spent = limite.names("youtube.com")
        k = garde.Lock()
        blocked, allow = k.effective(1000, spent)
        self.assertIn("youtube.com", blocked)
        self.assertIn("studio.youtube.com", allow)
        k.apply("soft", dict(rules={"x.com": 9000}, allow=["m.youtube.com"]), 1000)
        self.assertNotIn("m.youtube.com", k.effective(1001, spent)[1])
        k.apply("lock", dict(domains=["youtube.com"], until=5000), 1000)
        self.assertNotIn("studio.youtube.com", k.effective(1001, spent)[1])

    def test_firewall(self):
        idle = garde.firewall((), ())
        self.assertIn("-A ORBITE_SORTIE -p udp --dport 443 -m length --length 1228", idle)
        self.assertNotIn("--dport 443 -j", idle)
        self.assertNotIn("-A ORBITE ", idle)
        self.assertIn("|1603|", idle)  # toutes les variantes, pas seulement 160301
        self.assertNotIn("x.com", idle)
        full = garde.firewall(("x.com",), ())
        self.assertIn("-A ORBITE -p udp --dport 443", full)
        self.assertIn("-m multiport --dports 53,853", full)
        self.assertIn(garde.sni("x.com"), full)
        self.assertIn(garde.sni("dns.google"), full)


class Programs(unittest.TestCase):
    def measure(
        self, host="x.com", program="zen", fresh=True, studio=False, roots=(), blind=(), rounds=2
    ):
        t = limite.Traffic(garde.is_browser)
        key = ("192.0.2.1", 40000, "192.0.2.2", 443)
        t.flows = {key: [limite.network(host), host.endswith(limite.VIDEO), 0, 0]}
        out = (
            "0 0 192.0.2.1:40000 192.0.2.2:443 "
            f'users:(("{program}",pid=999999999,fd=3)) bytes_received:%d\n'
        )
        outs = [mock.Mock(stdout=out % (500000 * (i + 1))) for i in range(rounds)]
        with (
            mock.patch.object(limite.subprocess, "run", side_effect=outs),
            mock.patch.object(t, "witnessed", return_value=set(roots)),
        ):
            for i in range(rounds):
                active = t.poll(100 + 5 * i, fresh, studio, set(blind))
            return active

    def test_traffic(self):
        module = {999999999}
        self.assertEqual(self.measure(fresh=False, roots=module), {"x.com"})
        self.assertEqual(self.measure(roots=module), set())
        self.assertEqual(self.measure(), {"x.com"})
        self.assertEqual(self.measure(rounds=1), set())
        self.assertEqual(self.measure(roots=module, blind=module), {"x.com"})
        self.assertEqual(self.measure(roots=module, blind={5}), set())
        self.assertEqual(self.measure(program="Discord", host="discord.com"), set())
        self.assertEqual(
            self.measure(program="Discord", host="discord.com", fresh=False), {"discord.com"}
        )
        self.assertEqual(self.measure(program="curl", fresh=False), set())
        video = dict(host="r1.googlevideo.com", roots=module)
        self.assertEqual(self.measure(**video), {"youtube.com"})
        self.assertEqual(self.measure(studio=True, **video), set())


if __name__ == "__main__":
    unittest.main()
