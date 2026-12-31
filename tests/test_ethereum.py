"""Ethereum panel: Helios local RPC preferred, public RPC fallback, never sends txs."""
import unittest
from unittest.mock import patch

from nw.ethereum import collect_ethereum, is_dev_client, trusted_mainnet_rpc, wei_to_gwei


def _mainnet_rpc(url_fragment, client, block="0x10", chain="0x1"):
    def fake_rpc(url, method, params=None, timeout=6):
        if url_fragment not in url:
            raise OSError("wrong url")
        if method == "web3_clientVersion":
            return client
        if method == "eth_chainId":
            return chain
        if method == "eth_blockNumber":
            return block
        if method == "eth_gasPrice":
            return "0x3b9aca00"
        if method == "eth_syncing":
            return False
        if method == "eth_getBlockByNumber":
            return {"number": block, "timestamp": "0x64", "baseFeePerGas": "0x3b9aca00"}
        if method == "eth_maxPriorityFeePerGas":
            return "0x1"
        raise AssertionError("unexpected %s %s" % (url, method))
    return fake_rpc


class EthereumTests(unittest.TestCase):
    def test_wei_to_gwei(self):
        self.assertAlmostEqual(wei_to_gwei(15_000_000_000), 15.0)
        self.assertIsNone(wei_to_gwei(None))

    def test_dev_clients_are_rejected(self):
        self.assertTrue(is_dev_client("anvil/v1.7.1"))
        self.assertTrue(is_dev_client("HardhatNetwork/2.22.0"))
        self.assertFalse(is_dev_client("helios/0.9.0"))

    def test_prefers_helios_when_local_rpc_answers(self):
        fake_rpc = _mainnet_rpc("8546", "helios/0.9.0")
        with patch("nw.ethereum.eth_rpc", side_effect=fake_rpc), \
             patch("nw.ethereum.maybe_start_helios"), \
             patch("nw.ethereum.beacon_sync", return_value={"is_syncing": False, "head_slot": 99}):
            p = collect_ethereum({"helios_rpc": "http://127.0.0.1:8546"})
        self.assertTrue(p["ok"])
        self.assertEqual(p["metrics"]["source"], "helios")
        self.assertEqual(p["metrics"]["block"], 16)
        self.assertAlmostEqual(p["metrics"]["gas_gwei"], 1.0)
        self.assertFalse(p["metrics"]["syncing"])
        self.assertEqual(p["metrics"]["chain_id"], 1)

    def test_anvil_on_8545_is_ignored_and_public_rpc_is_used(self):
        def fake_rpc(url, method, params=None, timeout=6):
            if "8545" in url:
                if method == "web3_clientVersion":
                    return "anvil/v1.7.1"
                if method == "eth_chainId":
                    return "0x7a69"  # 31337
                if method == "eth_blockNumber":
                    return "0x25"  # 37
                raise AssertionError("must not read chain data from anvil: %s" % method)
            if "127.0.0.1" in url:
                raise OSError("no helios")
            if method == "web3_clientVersion":
                return "reth/public"
            if method == "eth_chainId":
                return "0x1"
            if method == "eth_blockNumber":
                return "0x1982b07"
            if method == "eth_gasPrice":
                return "0x77359400"
            if method == "eth_syncing":
                return False
            if method == "eth_getBlockByNumber":
                return {"number": "0x1982b07", "timestamp": "0x10", "baseFeePerGas": "0x77359400"}
            if method == "eth_maxPriorityFeePerGas":
                return "0x2"
            raise AssertionError(method)

        with patch("nw.ethereum.eth_rpc", side_effect=fake_rpc), \
             patch("nw.ethereum.maybe_start_helios"), \
             patch("nw.ethereum.beacon_sync", return_value={"is_syncing": False, "head_slot": 7}):
            p = collect_ethereum({
                "helios_rpc": "http://127.0.0.1:8545",
                "helios_port": 8546,
                "public_rpc": "https://ethereum-rpc.publicnode.com",
                "start_helios": False,
            })
        self.assertTrue(p["ok"])
        self.assertEqual(p["metrics"]["source"], "public RPC")
        self.assertNotEqual(p["metrics"]["block"], 37)
        self.assertEqual(p["metrics"]["block"], 0x1982B07)
        self.assertIn("PublicNode", p["detail"])
        self.assertIn("anvil", p["detail"].lower())

    def test_untrusted_local_rpc_falls_through_to_helios_port(self):
        def fake_rpc(url, method, params=None, timeout=6):
            if "8545" in url:
                if method == "web3_clientVersion":
                    return "anvil/v1.7.1"
                if method == "eth_chainId":
                    return "0x7a69"
                raise OSError("anvil ignored")
            if "8546" in url:
                return _mainnet_rpc("8546", "helios/0.10.0", block="0x11")(url, method, params, timeout)
            raise OSError("no public")

        with patch("nw.ethereum.eth_rpc", side_effect=fake_rpc), \
             patch("nw.ethereum.maybe_start_helios"), \
             patch("nw.ethereum.beacon_sync", return_value={"is_syncing": False, "head_slot": 3}):
            p = collect_ethereum({
                "helios_rpc": "http://127.0.0.1:8545",
                "helios_port": 8546,
                "start_helios": False,
            })
        self.assertEqual(p["metrics"]["source"], "helios")
        self.assertEqual(p["metrics"]["block"], 17)
        self.assertIn("Helios", p["detail"])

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
            if method == "eth_chainId":
                return "0x1"
            raise AssertionError(method)

        with patch("nw.ethereum.eth_rpc", side_effect=fake_rpc), \
             patch("nw.ethereum.maybe_start_helios"), \
             patch("nw.ethereum.beacon_sync", return_value={"is_syncing": False, "head_slot": 7}):
            p = collect_ethereum({
                "helios_rpc": "http://127.0.0.1:8546",
                "public_rpc": "https://ethereum-rpc.publicnode.com",
            })
        self.assertTrue(p["ok"])
        self.assertEqual(p["metrics"]["source"], "public RPC")
        self.assertEqual(p["metrics"]["block"], 32)
        self.assertEqual(p["metrics"]["consensus_slot"], 7)

    def test_trusted_mainnet_requires_chain_id_1(self):
        def fake_rpc(url, method, params=None, timeout=6):
            if method == "web3_clientVersion":
                return "reth/v1"
            if method == "eth_chainId":
                return "0x7a69"
            raise AssertionError(method)

        with patch("nw.ethereum.eth_rpc", side_effect=fake_rpc):
            ok_mainnet, reason = trusted_mainnet_rpc("http://127.0.0.1:8546")
        self.assertFalse(ok_mainnet)
        self.assertIn("31337", reason)

    def test_not_connected_when_all_rpc_fail(self):
        with patch("nw.ethereum.eth_rpc", side_effect=OSError("down")), \
             patch("nw.ethereum.maybe_start_helios"), \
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
             patch("nw.ethereum.maybe_start_helios"), \
             patch("nw.ethereum.beacon_sync", return_value=None):
            collect_ethereum({"public_rpc": "https://example.invalid"})
        for method in seen:
            self.assertFalse(method.startswith("eth_send"))
            self.assertNotEqual(method, "eth_sendRawTransaction")


if __name__ == "__main__":
    unittest.main()
