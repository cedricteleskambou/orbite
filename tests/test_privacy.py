import json
import unittest
from unittest.mock import patch

from orbite.assistant import propose
from orbite.core import Engine, allows, hostname


class DataBoundary(unittest.TestCase):
    def test_catalog_is_static(self):
        with patch("orbite.assistant.http.client.HTTPConnection") as connection:
            http = connection.return_value
            http.getresponse.return_value.read.return_value = json.dumps(
                {"response": '{"ids":[0,-1,9999,0,true,"unsafe"]}'}
            ).encode()
            answer = propose("Projet", ["private.application"], "test-model")
            connection.assert_called_once_with("127.0.0.1", 11434, timeout=12)
            self.assertNotIn("private.application", str(http.request.call_args))
            self.assertEqual(len(answer["resources"]), 1)
            self.assertNotIn("unsafe", str(answer))

    def test_missing_local_model(self):
        with patch("orbite.assistant.http.client.HTTPConnection", side_effect=OSError):
            answer = propose("Étudier une thèse", [], "absent")
            self.assertIn("scholar.google.com", answer["resources"])

    def test_url_granularity(self):
        link = "https://example.org/article?a=1"
        self.assertFalse(allows(link, link + "&b=2"))
        self.assertFalse(allows(link, link.replace("https:", "http:")))
        self.assertFalse(allows("example.org", "https://user@example.org/"))
        self.assertEqual(hostname("https://www.EXAMPLE.org/news?name=private"), "example.org")

    def test_clear_usage_keeps_task(self):
        engine = Engine(":memory:")
        self.addCleanup(engine.db.close)
        engine.apply("settings", {"tracking": True})
        engine.apply("task", {"title": "Draft", "minutes": 50})
        engine.observe("app", "writer", "Omarchy", 20)
        engine.apply("clearUsage", {})
        self.assertEqual(engine.stats(1)["rows"], [])
        self.assertEqual(engine.s["tasks"][0]["title"], "Draft")
