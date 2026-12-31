"""Bitcoin panel: local RPC snapshot, ETA, and public fallback."""
import unittest
from unittest.mock import patch

from nw.bitcoin import collect_bitcoin, eta_seconds, sync_percent


class FakeRPC:
    def __init__(self, mapping):
        self.mapping = mapping

    def call(self, method, *params):
        if method not in self.mapping:
            raise RuntimeError("unexpected " + method)
        val = self.mapping[method]
        return val(*params) if callable(val) else val


CHAIN = {
    "chain": "main",
    "blocks": 800000,
    "headers": 800100,
    "verificationprogress": 0.991,
    "initialblockdownload": True,
    "pruned": True,
    "pruneheight": 700000,
    "bestblockhash": "abc",
    "size_on_disk": 2_000_000_000,
}
NET = {
    "subversion": "/Satoshi:28.0.0/",
    "connections": 10,
    "connections_in": 3,
    "connections_out": 7,
}
MEMPOOL = {"size": 12000, "bytes": 8_000_000, "mempoolminfee": 0.00001}


class BitcoinTests(unittest.TestCase):
    def test_sync_percent(self):
        self.assertAlmostEqual(sync_percent(0.991), 99.1)
        self.assertEqual(sync_percent(None), 0.0)

    def test_eta_from_progress_rate(self):
        # 1% progress in 100 seconds -> ~9% remaining -> ~900s
        samples = [(0, 0.90), (100, 0.91)]
        eta = eta_seconds(samples, 0.91)
        self.assertIsNotNone(eta)
        self.assertGreater(eta, 800)
        self.assertLess(eta, 1000)

    def test_eta_none_when_synced(self):
        self.assertIsNone(eta_seconds([(0, 0.99), (10, 1.0)], 1.0))

    def test_local_node_metrics(self):
        rpc = FakeRPC({
            "getblockchaininfo": CHAIN,
            "getnetworkinfo": NET,
            "getmempoolinfo": MEMPOOL,
            "getblockheader": {"time": 1_700_000_000},
        })
        with patch("nw.bitcoin.find_node", return_value=(rpc, "/tmp/btc", None)), \
             patch("nw.bitcoin.network_tip", return_value=800200):
            p = collect_bitcoin({})
        self.assertTrue(p["ok"])
        m = p["metrics"]
        self.assertEqual(m["blocks"], 800000)
        self.assertEqual(m["headers"], 800100)
        self.assertEqual(m["network_tip"], 800200)
        self.assertEqual(m["peers"], 10)
        self.assertEqual(m["mempool_tx"], 12000)
        self.assertTrue(m["pruned"])
        self.assertAlmostEqual(m["sync_percent"], 99.1)
        self.assertEqual(m["disk_bytes"], 2_000_000_000)
        self.assertIn("verification_progress", m)

    def test_falls_back_to_public_when_no_local_node(self):
        public = {
            "source": "mempool.space (public)",
            "blocks": 900000,
            "mempool_tx": 5000,
            "mempool_bytes": 1_000_000,
        }
        with patch("nw.bitcoin.find_node", return_value=(None, None, "no RPC")), \
             patch("nw.bitcoin.collect_public", return_value=public):
            p = collect_bitcoin({})
        self.assertTrue(p["ok"])
        self.assertEqual(p["metrics"]["source"], "mempool.space (public)")
        self.assertEqual(p["metrics"]["blocks"], 900000)
        self.assertIn("local node", p["detail"].lower())

    def test_not_connected_when_public_also_fails(self):
        with patch("nw.bitcoin.find_node", return_value=(None, None, "no RPC")), \
             patch("nw.bitcoin.collect_public", side_effect=OSError("offline")):
            p = collect_bitcoin({})
        self.assertEqual(p["status"], "not connected")
        self.assertFalse(p["ok"])


if __name__ == "__main__":
    unittest.main()
