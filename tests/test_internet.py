"""Internet / ISP panel: link state, public IP lookup, latency, speed-test schedule."""
import unittest
from unittest.mock import patch

from nw.internet import (
    collect_internet,
    isp_from_org,
    jitter_ms,
    parse_ipinfo,
    should_run_speedtest,
)


class InternetTests(unittest.TestCase):
    def test_parse_ipinfo(self):
        info = parse_ipinfo({
            "ip": "203.0.113.9",
            "org": "AS14593 Space Exploration Technologies Corporation",
            "city": "Los Angeles",
            "country": "US",
        })
        self.assertEqual(info["public_ip"], "203.0.113.9")
        self.assertIn("Space Exploration", info["isp"])
        self.assertEqual(info["country"], "US")

    def test_isp_from_org_strips_asn(self):
        self.assertEqual(isp_from_org("AS15169 Google LLC"), "Google LLC")
        self.assertEqual(isp_from_org("Google Fiber"), "Google Fiber")

    def test_jitter(self):
        self.assertAlmostEqual(jitter_ms([10, 12, 11, 20]), 4.0, places=1)
        self.assertIsNone(jitter_ms([10]))

    def test_speedtest_schedule(self):
        self.assertTrue(should_run_speedtest(None, now=1000, interval_s=3600))
        self.assertFalse(should_run_speedtest(900, now=1000, interval_s=3600))
        self.assertTrue(should_run_speedtest(100, now=4000, interval_s=3600))

    def test_collect_ok(self):
        with patch("nw.internet.link_status", return_value={"up": True, "iface": "en0", "kind": "Wi-Fi"}), \
             patch("nw.internet.lookup_public", return_value={
                 "public_ip": "203.0.113.9", "isp": "Google Fiber", "city": "KC", "country": "US"}), \
             patch("nw.internet.measure_latency", return_value=[
                 {"host": "1.1.1.1", "latency_ms": 12.0, "jitter_ms": 1.2, "loss": 0.0}]), \
             patch("nw.internet.cached_speedtest", return_value={
                 "download_mbps": 200.0, "upload_mbps": 20.0, "at": 1}):
            p = collect_internet({"speedtest_interval_hours": 3})
        self.assertTrue(p["ok"])
        self.assertEqual(p["metrics"]["isp"], "Google Fiber")
        self.assertTrue(p["metrics"]["up"])
        self.assertEqual(p["metrics"]["latency"][0]["host"], "1.1.1.1")

    def test_link_down_is_not_connected(self):
        with patch("nw.internet.link_status", return_value={"up": False, "iface": None, "kind": None}):
            p = collect_internet({})
        self.assertEqual(p["status"], "not connected")


if __name__ == "__main__":
    unittest.main()
