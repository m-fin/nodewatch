"""Dashboard HTTP API: all panels present, secrets stripped, LAN bind."""
import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from nw.server import make_handler
from nw.status import ok


def fake_snapshot():
    return {
        "time": 1,
        "panels": {
            "bitcoin": ok("bitcoin", "local node", {"blocks": 1}),
            "ethereum": ok("ethereum", "public RPC", {"block": 2}),
            "internet": ok("internet", "up", {"isp": "Example ISP"}),
            "starlink": {"id": "starlink", "ok": False, "status": "not connected",
                         "detail": "dish not reachable", "metrics": {}, "title": "Starlink"},
            "hotspot": ok("hotspot", "Pixel 7", {"battery_percent": 50}),
            "github": ok("github", "public API", {"open_pr_count": 0}),
        },
    }


class DashboardTests(unittest.TestCase):
    def setUp(self):
        handler = make_handler(snapshot_fn=fake_snapshot, static_dir=None)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def get(self, path):
        with urllib.request.urlopen("http://127.0.0.1:%s%s" % (self.port, path), timeout=5) as r:
            return r.status, r.read(), r.headers.get("Content-Type", "")

    def test_api_status_has_all_panels(self):
        status, body, ctype = self.get("/api/status")
        self.assertEqual(status, 200)
        self.assertIn("json", ctype)
        data = json.loads(body.decode())
        for name in ("bitcoin", "ethereum", "internet", "starlink", "hotspot", "github"):
            self.assertIn(name, data["panels"])
        self.assertEqual(data["panels"]["starlink"]["status"], "not connected")

    def test_index_html(self):
        status, body, ctype = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn(b"NodeWatch", body)

    def test_api_never_leaks_rpc_secrets(self):
        leaked = fake_snapshot()
        leaked["panels"]["bitcoin"]["metrics"]["rpcpassword"] = "secret"
        leaked["panels"]["bitcoin"]["metrics"]["cookie"] = "user:pass"

        handler = make_handler(snapshot_fn=lambda: leaked, static_dir=None)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen("http://127.0.0.1:%s/api/status" % port, timeout=5) as r:
                body = r.read().decode()
            self.assertNotIn("secret", body)
            self.assertNotIn("user:pass", body)
        finally:
            httpd.shutdown()
            httpd.server_close()


class CollectAllTests(unittest.TestCase):
    def test_one_failure_does_not_break_others(self):
        from nw.collect import collect_all

        def boom(_cfg):
            raise RuntimeError("adb missing")

        with patch("nw.collect.collect_bitcoin", return_value=ok("bitcoin", "n", {})), \
             patch("nw.collect.collect_ethereum", return_value=ok("ethereum", "n", {})), \
             patch("nw.collect.collect_internet", return_value=ok("internet", "n", {})), \
             patch("nw.collect.collect_starlink", return_value=ok("starlink", "n", {})), \
             patch("nw.collect.collect_hotspot", side_effect=boom), \
             patch("nw.collect.collect_github", return_value=ok("github", "n", {})):
            snap = collect_all({})
        self.assertTrue(snap["panels"]["bitcoin"]["ok"])
        self.assertEqual(snap["panels"]["hotspot"]["status"], "not connected")
        self.assertTrue(snap["panels"]["github"]["ok"])


if __name__ == "__main__":
    unittest.main()
