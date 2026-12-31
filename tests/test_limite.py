"""Compteur de la limite quotidienne : temps, horloge et saisies, sans réseau ni root."""

import os
import socket
import ssl
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "garde"), str(ROOT)]
import limite

from orbite.core import SOCIAL_ALIASES, SOCIAL_DOMAINS

T = 1_800_000_000.0  # un instant fixe, en début de journée universelle
T -= T % 86400 - 3600
DAY = 86400


def spend(d, now, nets, seconds=limite.LIMIT):
    for _ in range(int(seconds // 5)):
        d.add(nets, 5, now, 0)


def packet(name, v6=False):
    """Vraie ouverture TLS, précédée d'en-têtes IP et TCP écrits à la main."""
    out = ssl.MemoryBIO()
    tls = ssl.create_default_context().wrap_bio(ssl.MemoryBIO(), out, server_hostname=name)
    try:
        tls.do_handshake()
    except ssl.SSLWantReadError:
        pass
    data = out.read()
    tcp = struct.pack("!HHIIBBHHH", 40000, 443, 0, 0, 0x50, 0x18, 65535, 0, 0) + data
    if v6:
        ends = [socket.inet_pton(socket.AF_INET6, a) for a in ("2001:db8::1", "2001:db8::2")]
        return struct.pack("!IHBB", 6 << 28, len(tcp), 6, 64) + b"".join(ends) + tcp
    ends = [socket.inet_aton(a) for a in ("192.0.2.1", "192.0.2.2")]
    return struct.pack("!BBHHHBBH", 0x45, 0, 20 + len(tcp), 0, 0, 64, 6, 0) + b"".join(ends) + tcp


class Count(unittest.TestCase):
    def setUp(self):
        self.d = limite.Daily()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "limite.json"

    def test_trips_at_limit_with_aliases_only_for_that_network(self):
        spend(self.d, T, {"youtube.com"}, limite.LIMIT - 5)
        self.assertEqual(self.d.closed(T), ())
        self.assertTrue(self.d.add({"youtube.com"}, 5, T, 0))
        self.assertEqual(self.d.blocked(T), ("youtube.com",))
        for name in ("youtube.com", "youtu.be", "googlevideo.com", "youtubei.googleapis.com"):
            self.assertIn(name, self.d.closed(T))
        self.assertNotIn("x.com", self.d.closed(T))

    def test_two_networks_and_stale_report(self):
        self.d.seen(dict(hosts=["www.reddit.com", "studio.youtube.com", "a.org"]), 100)
        self.d.add({"x.com"}, 5, T, 101)
        self.assertEqual(self.d.used(T), {"x.com": 5, "reddit.com": 5})
        self.d.add(set(), 5, T, 100 + limite.FRESH)
        self.assertEqual(self.d.used(T), {"x.com": 5, "reddit.com": 5})

    def test_persistence_corruption_and_day_change(self):
        self.d.path = self.path
        spend(self.d, T, {"x.com"})
        self.d.save()
        self.assertEqual(limite.Daily(self.path).blocked(T), ("x.com",))
        self.assertEqual(self.d.blocked(T + DAY), ())
        self.assertEqual(self.d.used(T + DAY), {})
        for bad in ("{", "[]", '{"days": 3}', ""):
            self.path.write_text(bad)
            self.assertEqual(limite.Daily(self.path).used(T), {})

    def test_manual_clock_change_gives_nothing(self):
        self.assertEqual(self.d.now(T, 100, True), T)
        spend(self.d, T, {"x.com"})
        for wall in (T + 3 * DAY, T - 3 * DAY):
            now = self.d.now(wall, 101, False)
            self.assertLess(now - T, 5)
            self.assertEqual(self.d.blocked(now), ("x.com",))
        later = self.d.now(T + DAY, 200, True)
        self.assertEqual(self.d.blocked(later), ())
        self.assertEqual(self.d.blocked(self.d.now(T, 201, True)), ("x.com",))

    def test_reload_unsynced_keeps_clock_and_opening(self):
        self.d.path = self.path
        now = self.d.now(time.time(), 100, True)
        self.d.s["open"] = now + limite.OPEN
        self.d.save()
        d = limite.Daily(self.path)
        self.assertEqual(d.now(now + 3 * DAY, 5, False), now, "horloge perdue au rechargement")
        self.assertTrue(d.opened(now), "ouverture perdue au rechargement")

    def test_codes(self):
        d, gap = self.d, limite.GAP
        d.code(T)
        with self.assertRaises(ValueError):
            d.code(T + gap - 1)
        d.code(T + gap)
        d.code(T + gap + limite.LATE + 1)  # trop tard : la série repart
        self.assertEqual(d.status(T + gap + limite.LATE + 1)["codes"], 1)
        t = T + gap + limite.LATE + 1
        for _ in range(limite.CODES - 1):
            self.assertFalse(d.opened(t))
            t += gap
            d.code(t)
        self.assertTrue(d.opened(t))
        with self.assertRaises(ValueError):
            d.code(t + gap)
        spend(d, t, {"x.com"})
        self.assertEqual(d.used(t), {})
        end = t + limite.OPEN
        self.assertFalse(d.opened(end))
        spend(d, end, {"x.com"})
        self.assertEqual(d.blocked(end), ("x.com",))


class Names(unittest.TestCase):
    def test_same_networks_as_orbite(self):
        ours = {x for n in limite.NETWORKS for x in limite.names(n)}
        theirs = {*SOCIAL_DOMAINS, *(x for v in SOCIAL_ALIASES.values() for x in v)}
        self.assertEqual(ours, theirs)

    def test_media_servers_count_without_being_blocked(self):
        self.assertEqual(limite.carrier("cf-st.sc-cdn.net"), "snapchat.com")
        self.assertEqual(limite.carrier("instagram.foua1-1.fna.fbcdn.net"), "instagram.com")
        self.assertEqual(limite.carrier("scontent.xx.fbcdn.net"), "facebook.com")
        for host in ("mmg.whatsapp.net", "web.telegram.org", "studio.youtube.com"):
            self.assertEqual(limite.carrier(host), "")
        self.assertFalse(set(limite.MEDIA) & {x for n in limite.NETWORKS for x in limite.names(n)})

    def test_hello(self):
        for v6 in (False, True):
            p = packet("www.youtube.com", v6)
            key, name = limite.hello(p)
            self.assertEqual(name, "www.youtube.com")
            self.assertEqual((key[1], key[3]), (40000, 443))
            self.assertEqual(key[2], "2001:db8::2" if v6 else "192.0.2.2")
            start = (40 if v6 else 20) + 20
            self.assertIsNone(limite.hello(p[: start + 50]))
        body = limite.attribute(1, b"abcd") + limite.attribute(9, b"paquet")
        head = struct.pack("IHHII", 20 + len(body), 0x400, 0, 0, 0) + b"\0" * 4
        self.assertEqual(limite.packets((head + body) * 2), [b"paquet"] * 2)
        self.assertEqual(limite.packets(b"\1" * 40), [])
        for junk in (b"", b"\x45", b"\x60" * 60, os.urandom(200)):
            self.assertIsNone(limite.hello(junk))


if __name__ == "__main__":
    unittest.main()
