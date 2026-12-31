"""Optional Starlink dish: protobuf status decode and auto-detect."""
import struct
import unittest
from unittest.mock import patch

from nw.starlink import collect_starlink, decode_dish_status, encode_get_status_request


def _varint(n):
    out = bytearray()
    while n > 0x7F:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


def _key(field, wire):
    return _varint((field << 3) | wire)


def _ld(field, payload):
    return _key(field, 2) + _varint(len(payload)) + payload


def _f32(field, value):
    return _key(field, 5) + struct.pack("<f", value)


def _string(field, value):
    raw = value.encode()
    return _ld(field, raw)


def fixture_response():
    info = _string(1, "ut-test") + _string(3, "1.2.3.uterm.release")
    state = _key(1, 0) + _varint(3600)
    obstruction = _f32(1, 0.02)
    dish = (
        _ld(1, info)
        + _ld(2, state)
        + _f32(1003, 0.01)
        + _ld(1004, obstruction)
        + _f32(1007, 50_000_000.0)
        + _f32(1008, 10_000_000.0)
        + _f32(1009, 35.5)
    )
    # Response.dish_get_status = 2004
    return _ld(2004, dish)


class StarlinkTests(unittest.TestCase):
    def test_encode_get_status_is_read_only_field(self):
        payload = encode_get_status_request()
        # field 1004, length-delimited, empty GetStatusRequest
        self.assertTrue(payload.endswith(b"\x00") or b"\x00" in payload)
        self.assertGreater(len(payload), 2)

    def test_decode_dish_status(self):
        m = decode_dish_status(fixture_response())
        self.assertEqual(m["id"], "ut-test")
        self.assertEqual(m["software_version"], "1.2.3.uterm.release")
        self.assertEqual(m["uptime_s"], 3600)
        self.assertAlmostEqual(m["pop_ping_latency_ms"], 35.5, places=1)
        self.assertAlmostEqual(m["downlink_mbps"], 50.0, places=0)
        self.assertAlmostEqual(m["fraction_obstructed"], 0.02, places=2)

    def test_not_connected_when_dish_absent(self):
        with patch("nw.starlink.dish_reachable", return_value=False):
            p = collect_starlink({"host": "192.168.100.1", "port": 9200})
        self.assertEqual(p["status"], "not connected")

    def test_collect_ok(self):
        with patch("nw.starlink.dish_reachable", return_value=True), \
             patch("nw.starlink.fetch_status_bytes", return_value=fixture_response()):
            p = collect_starlink({})
        self.assertTrue(p["ok"])
        self.assertAlmostEqual(p["metrics"]["pop_ping_latency_ms"], 35.5, places=1)


if __name__ == "__main__":
    unittest.main()
