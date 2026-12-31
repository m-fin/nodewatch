"""Ethereum panel: Helios local RPC preferred, public RPC fallback, never sends txs."""
import unittest
from unittest.mock import patch

from nw.ethereum import collect_ethereum, wei_to_gwei


class EthereumTests(unittest.TestCase):
    def test_wei_to_gwei(self):
        self.assertAlmostEqual(wei_to_gwei(15_000_000_000), 15.0)
        self.assertIsNone(wei_to_gwei(None))

    def test_prefers_helios_when_local_rpc_answers(self):
        def fake_rpc(url, method, params=None, timeout=6):
            if "8545" in url and method == "web3_clientVersion":
                return "helios/0.9.0"
            if "8545" in url and method == "eth_blockNumber":
                return "0x10"
            if "8545" in url and method == "eth_gasPrice":
                return "0x3b9aca00"
            if "8545" in url and method == "eth_syncing":
                return False
            if "8545" in url and method == "eth_getBlockByNumber":
                return {"number": "0x10", "timestamp": "0x64", "baseFeePerGas": "0x3b9aca00"}
            if "8545" in url and method == "eth_maxPriorityFeePerGas":
                return "0x1"
            raise AssertionError("unexpected %s %s" % (url, method))

        with patch("nw.ethereum.eth_rpc", side_effect=fake_rpc), \
             patch("nw.ethereum.beacon_sync", return_value={"is_syncing": False, "head_slot": 99}):
            p = collect_ethereum({"helios_rpc": "http://127.0.0.1:8545"})
        self.assertTrue(p["ok"])
        self.assertEqual(p["metrics"]["source"], "helios")
        self.assertEqual(p["metrics"]["block"], 16)
        self.assertAlmostEqual(p["metrics"]["gas_gwei"], 1.0)
        self.assertFalse(p["metrics"]["syncing"])

    def test_public_rpc_fallback(self):
        def fake_rpc(url, method, params=None, timeout=6):
            if "127.0.0.1" in url:
                raise OSError("no helios")
            if method == "eth_blockNumber":
                return "0x20"
            if method == "eth_gasPrice":
                return "0x77359400"
            if method == "eth_syncing":
                return False
            if method == "eth_getBlockByNumber":
                return {"number": "0x20", "timestamp": "0x10", "baseFeePerGas": "0x77359400"}
            if method == "eth_maxPriorityFeePerGas":
                return "0x2"
            if method == "web3_clientVersion":
                return "public"
            raise AssertionError(method)

        with patch("nw.ethereum.eth_rpc", side_effect=fake_rpc), \
             patch("nw.ethereum.beacon_sync", return_value={"is_syncing": False, "head_slot": 7}):
            p = collect_ethereum({
                "helios_rpc": "http://127.0.0.1:8545",
                "public_rpc": "https://ethereum-rpc.publicnode.com",
            })
        self.assertTrue(p["ok"])
        self.assertEqual(p["metrics"]["source"], "public RPC")
        self.assertEqual(p["metrics"]["block"], 32)
        self.assertEqual(p["metrics"]["consensus_slot"], 7)

    def test_not_connected_when_all_rpc_fail(self):
        with patch("nw.ethereum.eth_rpc", side_effect=OSError("down")), \
             patch("nw.ethereum.beacon_sync", side_effect=OSError("down")):
            p = collect_ethereum({})
        self.assertEqual(p["status"], "not connected")

    def test_never_calls_send_transaction(self):
        seen = []

        def fake_rpc(url, method, params=None, timeout=6):
            seen.append(method)
            if method == "web3_clientVersion":
                raise OSError("no helios")
            if method == "eth_blockNumber":
                return "0x1"
            if method == "eth_gasPrice":
                return "0x1"
            if method == "eth_syncing":
                return False
            if method == "eth_getBlockByNumber":
                return {"number": "0x1", "timestamp": "0x1"}
            if method == "eth_maxPriorityFeePerGas":
                return "0x1"
            return None

        with patch("nw.ethereum.eth_rpc", side_effect=fake_rpc), \
             patch("nw.ethereum.beacon_sync", return_value=None):
            collect_ethereum({"public_rpc": "https://example.invalid"})
        for method in seen:
            self.assertFalse(method.startswith("eth_send"))
            self.assertNotEqual(method, "eth_sendRawTransaction")


if __name__ == "__main__":
    unittest.main()
