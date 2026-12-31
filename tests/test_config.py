"""Default Helios RPC must not collide with the common Anvil/Hardhat port 8545."""
import json
import tempfile
import unittest
from pathlib import Path

from nw.config import DEFAULTS, load_config, migrate_config


class ConfigTests(unittest.TestCase):
    def test_default_helios_port_is_8546(self):
        self.assertEqual(DEFAULTS["ethereum"]["helios_port"], 8546)
        self.assertIn("8546", DEFAULTS["ethereum"]["helios_rpc"])
        self.assertNotIn("8545", DEFAULTS["ethereum"]["helios_rpc"])

    def test_migrate_old_8545_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "ethereum": {"helios_rpc": "http://127.0.0.1:8545"}
            }))
            changed = migrate_config(path)
            self.assertTrue(changed)
            data = json.loads(path.read_text())
            self.assertEqual(data["ethereum"]["helios_rpc"], "http://127.0.0.1:8546")
            self.assertEqual(data["ethereum"]["helios_port"], 8546)
            cfg = load_config(path)
            self.assertIn("8546", cfg["ethereum"]["helios_rpc"])


if __name__ == "__main__":
    unittest.main()
