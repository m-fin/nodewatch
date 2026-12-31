"""Read-only Pixel / Android hotspot stats over adb. Never taps or changes settings."""
import os
import re

from nw.status import not_connected, ok
from nw.util import run, which

# Only these adb argument lists may run. Anything else is rejected.
ALLOWED_ADB = (
    ("get-state",),
    ("shell", "dumpsys", "battery"),
    ("shell", "dumpsys", "telephony.registry"),
    ("shell", "dumpsys", "tethering"),
    ("shell", "dumpsys", "connectivity"),
    ("shell", "dumpsys", "netstats"),
    ("shell", "getprop", "gsm.operator.alpha"),
    ("shell", "getprop", "gsm.network.type"),
)

NETWORK_TYPES = {
    "0": "unknown", "1": "GPRS", "2": "EDGE", "3": "UMTS", "4": "CDMA",
    "5": "EVDO_0", "6": "EVDO_A", "7": "1xRTT", "8": "HSDPA", "9": "HSUPA",
    "10": "HSPA", "11": "iDEN", "12": "EVDO_B", "13": "LTE", "14": "eHRPD",
    "15": "HSPA+", "16": "GSM", "17": "TD-SCDMA", "18": "IWLAN", "19": "LTE_CA",
    "20": "NR",
}


def _allowed(args):
    key = tuple(args)
    return key in ALLOWED_ADB


def run_adb(adb, serial, args, timeout=8):
    if not _allowed(args):
        raise ValueError("refusing non-read-only adb command: %s" % " ".join(args))
    cmd = [adb]
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(args)
    code, out, err = run(cmd, timeout=timeout)
    if code != 0:
        raise RuntimeError(err.strip() or out.strip() or "adb failed")
    return out


def device_present(adb, serial):
    if not adb or not os.path.exists(adb):
        found = which("adb")
        if not found:
            return False
        adb = found
    try:
        state = run_adb(adb, serial, ["get-state"], timeout=4).strip()
        return state == "device"
    except Exception:
        return False


def parse_battery(text):
    def grab(name, cast=str):
        match = re.search(r"%s:\s*(\S+)" % re.escape(name), text)
        if not match:
            return None
        try:
            return cast(match.group(1))
        except (TypeError, ValueError):
            return match.group(1)

    ac = grab("AC powered") == "true"
    usb = grab("USB powered") == "true"
    wireless = grab("Wireless powered") == "true"
    status = grab("status", int)
    plugged = "AC" if ac else "USB" if usb else "wireless" if wireless else None
    charging = status in (2, 5) or bool(plugged)
    temp = grab("temperature", int)
    return {
        "level": grab("level", int),
        "scale": grab("scale", int) or 100,
        "charging": charging,
        "plugged": plugged,
        "status": status,
        "temperature_c": (temp / 10.0) if temp is not None else None,
        "voltage_mv": grab("voltage", int),
    }


def parse_telephony(text):
    operator = None
    match = re.search(r"mOperatorAlphaLong=([^,}]+)", text)
    if match:
        operator = match.group(1).strip()
    net = None
    match = re.search(r"mDataNetworkType=(\d+)", text)
    if match:
        net = NETWORK_TYPES.get(match.group(1), match.group(1))
    rsrp = None
    match = re.search(r"rsrp=(-?\d+)", text)
    if match:
        rsrp = int(match.group(1))
    rssi = None
    match = re.search(r"rssi=(-?\d+)", text)
    if match:
        rssi = int(match.group(1))
    voice = None
    match = re.search(r"mVoiceRegState=\d+\((\w+)\)", text)
    if match:
        voice = match.group(1)
    return {
        "operator": operator,
        "network_type": net,
        "rsrp": rsrp,
        "rssi": rssi,
        "voice_reg": voice,
    }


def parse_tethering(text):
    lower = text.lower()
    on = False
    if re.search(r"usb tethering:\s*true", lower):
        on = True
    if re.search(r"wifi tether:\s*started", lower):
        on = True
    if "tethered" in lower and "not tethered" not in lower:
        if re.search(r"tether(ed|ing).*(rndis|ncm|wlan|wifi)", lower):
            on = True
    if re.search(r"usb tethering:\s*false", lower) and "started" not in lower and "wifi tether: started" not in lower:
        if not re.search(r"usb tethering:\s*true", lower):
            # keep on if wifi already detected
            pass
    return {"tethering": on}


def parse_data_usage(text):
    rx = tx = None
    match = re.search(r"rx[=:]?\s*(\d+).*tx[=:]?\s*(\d+)", text, re.I | re.S)
    if match:
        rx, tx = int(match.group(1)), int(match.group(2))
    else:
        rxs = [int(n) for n in re.findall(r"\brx(?:Bytes)?[=:](\d+)", text)]
        txs = [int(n) for n in re.findall(r"\btx(?:Bytes)?[=:](\d+)", text)]
        if rxs:
            rx = sum(rxs[:20])
        if txs:
            tx = sum(txs[:20])
    if rx is None and tx is None:
        return None
    return {"rx_bytes": rx, "tx_bytes": tx}


def collect_hotspot(cfg):
    cfg = cfg or {}
    adb = cfg.get("adb") or "/opt/homebrew/bin/adb"
    serial = cfg.get("serial") or ""
    if not os.path.exists(adb):
        alt = which("adb")
        if alt:
            adb = alt
    if not device_present(adb, serial):
        return not_connected("hotspot", "Pixel not connected over adb (%s)" % (serial or "default"))

    metrics = {"serial": serial, "adb": adb}
    try:
        battery = parse_battery(run_adb(adb, serial, ["shell", "dumpsys", "battery"]))
        metrics["battery_percent"] = battery.get("level")
        metrics["charging"] = battery.get("charging")
        metrics["plugged"] = battery.get("plugged")
        metrics["temperature_c"] = battery.get("temperature_c")
    except Exception as exc:
        return not_connected("hotspot", "battery query failed: %s" % exc)

    try:
        tel = parse_telephony(run_adb(adb, serial, ["shell", "dumpsys", "telephony.registry"]))
        metrics.update({
            "operator": tel.get("operator"),
            "network_type": tel.get("network_type"),
            "rsrp": tel.get("rsrp"),
            "rssi": tel.get("rssi"),
            "voice_reg": tel.get("voice_reg"),
        })
    except Exception:
        try:
            metrics["operator"] = run_adb(adb, serial, ["shell", "getprop", "gsm.operator.alpha"]).strip()
            raw = run_adb(adb, serial, ["shell", "getprop", "gsm.network.type"]).strip()
            metrics["network_type"] = NETWORK_TYPES.get(raw, raw)
        except Exception:
            pass

    tether_text = ""
    for args in (["shell", "dumpsys", "tethering"], ["shell", "dumpsys", "connectivity"]):
        try:
            tether_text += run_adb(adb, serial, args) + "\n"
        except Exception:
            continue
    metrics["tethering"] = parse_tethering(tether_text).get("tethering") if tether_text else None

    try:
        usage = parse_data_usage(run_adb(adb, serial, ["shell", "dumpsys", "netstats"], timeout=12))
        if usage:
            metrics["data_rx_bytes"] = usage.get("rx_bytes")
            metrics["data_tx_bytes"] = usage.get("tx_bytes")
    except Exception:
        pass

    detail = "battery %s%%" % metrics.get("battery_percent")
    if metrics.get("charging"):
        detail += ", charging"
    if metrics.get("tethering"):
        detail += ", tethering on"
    elif metrics.get("tethering") is False:
        detail += ", tethering off"
    return ok("hotspot", detail, metrics)
