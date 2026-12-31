"""Panel status helpers and isolation: one failed source must not take down the rest."""
import unittest

from nw.status import not_connected, ok, panel


class StatusTests(unittest.TestCase):
    def test_not_connected_shape(self):
        p = not_connected("bitcoin", "RPC refused")
        self.assertEqual(p["id"], "bitcoin")
        self.assertEqual(p["status"], "not connected")
        self.assertFalse(p["ok"])
        self.assertIn("RPC refused", p["detail"])
        self.assertEqual(p["metrics"], {})

    def test_ok_shape(self):
        p = ok("bitcoin", "local node", {"height": 100})
        self.assertTrue(p["ok"])
        self.assertEqual(p["status"], "ok")
        self.assertEqual(p["metrics"]["height"], 100)

    def test_panel_swallows_errors(self):
        def boom():
            raise RuntimeError("dish timeout")

        p = panel("starlink", boom)
        self.assertEqual(p["status"], "not connected")
        self.assertIn("dish timeout", p["detail"])

    def test_panel_passes_through_collector_result(self):
        p = panel("github", lambda: ok("github", "public API", {"open_prs": 2}))
        self.assertTrue(p["ok"])
        self.assertEqual(p["metrics"]["open_prs"], 2)


if __name__ == "__main__":
    unittest.main()
