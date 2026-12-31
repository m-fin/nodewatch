"""Pixel hotspot panel: parse adb dumps, refuse write commands."""
import unittest
from unittest.mock import patch

from nw.hotspot import (
    ALLOWED_ADB,
    collect_hotspot,
    parse_battery,
    parse_telephony,
    parse_tethering,
    run_adb,
)


BATTERY = """
Current Battery Service state:
  AC powered: false
  USB powered: true
  Wireless powered: false
  status: 2
  health: 2
  level: 76
  scale: 100
  voltage: 4100
  temperature: 312
"""

TELEPHONY = """
  mServiceState={mVoiceRegState=0(IN_SERVICE), mDataRegState=0(IN_SERVICE), mChannelNumber=0, duplexMode=0, mCellBandwidths=[], mOperatorAlphaLong=T-Mobile, mOperatorAlphaShort=T-Mobile, isManualNetworkSelection=false, mIsEmergencyOnly=false, mIsDataRoamingFromRegistration=false, mIsUsingCarrierAggregation=false, mLteEarfcnRsrpBoost=0, mNetworkRegistrationInfos=[...], mNrFrequencyRange=0, mOperatorAlphaLongRaw=T-Mobile, mOperatorAlphaShortRaw=T-Mobile, mDataNetworkType=13, mVoiceNetworkType=13}
  mSignalStrength=SignalStrength:{mCdma=..., mGsm=..., mWcdma=..., mTdscdma=..., mLte=CellSignalStrengthLte: rssi=-85 rsrp=-105 rsrq=-12 rssnr=8, mNr=..., primary=CellSignalStrengthLte}
"""

TETHER_ON = """
Tether state:
  USB tethering: true
  WiFi tether: started
"""


class HotspotTests(unittest.TestCase):
    def test_parse_battery(self):
        b = parse_battery(BATTERY)
        self.assertEqual(b["level"], 76)
        self.assertTrue(b["charging"])
        self.assertEqual(b["plugged"], "USB")
        self.assertAlmostEqual(b["temperature_c"], 31.2)

    def test_parse_telephony(self):
        t = parse_telephony(TELEPHONY)
        self.assertEqual(t["operator"], "T-Mobile")
        self.assertIn(t["network_type"], ("LTE", "13", "TD-SCDMA"))
        self.assertEqual(t["rsrp"], -105)

    def test_parse_tethering(self):
        self.assertTrue(parse_tethering(TETHER_ON)["tethering"])
        self.assertFalse(parse_tethering("Tether state:\n  USB tethering: false\n")["tethering"])

    def test_run_adb_rejects_write_commands(self):
        with self.assertRaises(ValueError):
            run_adb("/bin/adb", "serial", ["shell", "input", "tap", "1", "1"])
        with self.assertRaises(ValueError):
            run_adb("/bin/adb", "serial", ["shell", "settings", "put", "global", "wifi_on", "0"])
        with self.assertRaises(ValueError):
            run_adb("/bin/adb", "serial", ["reboot"])

    def test_allowlist_is_read_only(self):
        joined = " ".join(" ".join(cmd) for cmd in ALLOWED_ADB)
        self.assertNotIn("input tap", joined)
        self.assertNotIn("settings put", joined)
        self.assertNotIn("reboot", joined)

    def test_collect_not_connected_without_device(self):
        with patch("nw.hotspot.device_present", return_value=False):
            p = collect_hotspot({"adb": "/opt/homebrew/bin/adb", "serial": "28271FDH200B26"})
        self.assertEqual(p["status"], "not connected")

    def test_collect_ok(self):
        dumps = {
            ("shell", "dumpsys", "battery"): BATTERY,
            ("shell", "dumpsys", "telephony.registry"): TELEPHONY,
            ("shell", "dumpsys", "tethering"): TETHER_ON,
            ("shell", "dumpsys", "netstats"): "mUidStats: mobile rx=1000 tx=2000",
        }

        def fake_adb(adb, serial, args, timeout=8):
            return dumps.get(tuple(args), "")

        with patch("nw.hotspot.device_present", return_value=True), \
             patch("nw.hotspot.run_adb", side_effect=fake_adb), \
             patch("nw.hotspot.os.path.exists", return_value=True):
            p = collect_hotspot({"adb": "/opt/homebrew/bin/adb", "serial": "28271FDH200B26"})
        self.assertTrue(p["ok"])
        self.assertEqual(p["metrics"]["battery_percent"], 76)
        self.assertTrue(p["metrics"]["charging"])
        self.assertTrue(p["metrics"]["tethering"])


if __name__ == "__main__":
    unittest.main()
