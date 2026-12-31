"""Existing CLI still reports version; --serve is accepted."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODEWATCH = ROOT / "nodewatch"


class CliTests(unittest.TestCase):
    def test_version(self):
        out = subprocess.check_output([sys.executable, str(NODEWATCH), "--version"], text=True)
        self.assertIn("NodeWatch", out)

    def test_help_mentions_serve(self):
        out = subprocess.check_output([sys.executable, str(NODEWATCH), "--help"], text=True)
        self.assertIn("--serve", out)
        self.assertIn("--json", out)


if __name__ == "__main__":
    unittest.main()
