"""Internet / ISP panel: link, public IP, latency, lightweight periodic speed test."""
import os
import platform
import socket
import statistics
import time
import urllib.request

from nw.status import not_connected, ok
from nw.util import UA, http_json, run, which

_SPEED = {"at": None, "result": None}
_IP = {"at": 0, "result": None}


def isp_from_org(org):
    if not org:
        return None
    parts = org.split(" ", 1)
    if parts[0].upper().startswith("AS") and parts[0][2:].isdigit() and len(parts) == 2:
        return parts[1]
    return org


def parse_ipinfo(data):
    data = data or {}
    org = data.get("org") or data.get("isp") or data.get("asn_org")
    return {
        "public_ip": data.get("ip") or data.get("query"),
        "isp": isp_from_org(org) or data.get("org"),
        "city": data.get("city"),
        "region": data.get("region") or data.get("regionName"),
        "country": data.get("country"),
        "hostname": data.get("hostname"),
    }


def jitter_ms(samples):
    if not samples or len(samples) < 2:
        return None
    diffs = [abs(samples[i] - samples[i - 1]) for i in range(1, len(samples))]
    return round(sum(diffs) / len(diffs), 2)


def should_run_speedtest(last_at, now=None, interval_s=10800):
    now = time.time() if now is None else now
    if last_at is None:
        return True
    return (now - last_at) >= interval_s


def link_status():
    system = platform.system()
    iface = None
    up = False
    kind = None
    try:
        if system == "Darwin":
            code, out, _ = run(["route", "-n", "get", "default"], timeout=4)
            for line in out.splitlines():
                if "interface:" in line:
                    iface = line.split(":", 1)[1].strip()
            if iface:
                code, out, _ = run(["ifconfig", iface], timeout=4)
                up = "status: active" in out or ("inet " in out and "UP" in out)
                if iface.startswith("en") and "Wi-Fi" in out:
                    kind = "Wi-Fi"
                code2, ports, _ = run(["networksetup", "-listallhardwareports"], timeout=4)
                if iface and iface in ports:
                    block = ports.split(iface)[0].split("Hardware Port:")[-1]
                    kind = block.splitlines()[0].strip() if block else kind
        else:
            code, out, _ = run(["ip", "route", "show", "default"], timeout=4)
            parts = out.split()
            if "dev" in parts:
                iface = parts[parts.index("dev") + 1]
            if iface:
                code, out, _ = run(["ip", "-o", "link", "show", iface], timeout=4)
                up = "UP" in out or "state UP" in out
                kind = iface
    except Exception:
        pass
    if not iface:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(2)
            sock.connect(("1.1.1.1", 80))
            sock.close()
            up = True
            kind = kind or "default"
        except OSError:
            up = False
    return {"up": up, "iface": iface, "kind": kind}


def lookup_public(url):
    now = time.time()
    if _IP["result"] and now - _IP["at"] < 600:
        return _IP["result"]
    data = http_json(url or "https://ipinfo.io/json", timeout=8)
    if not isinstance(data, dict):
        raise RuntimeError("ip lookup failed")
    parsed = parse_ipinfo(data)
    _IP["at"] = now
    _IP["result"] = parsed
    return parsed


def _ping_host(host, count=4):
    ping = which("ping")
    samples = []
    lost = 0
    if ping:
        system = platform.system()
        if system == "Darwin":
            cmd = [ping, "-c", str(count), "-W", "2000", host]
        else:
            cmd = [ping, "-c", str(count), "-W", "2", host]
        try:
            code, out, err = run(cmd, timeout=count * 3 + 2)
            text = out or err
            for line in text.splitlines():
                if "time=" in line:
                    try:
                        part = line.split("time=")[1].split()[0]
                        samples.append(float(part.replace("ms", "")))
                    except (IndexError, ValueError):
                        pass
            if "packet loss" in text:
                for token in text.replace("%", " %").split():
                    pass
            import re
            match = re.search(r"(\d+(?:\.\d+)?)% packet loss", text)
            loss = float(match.group(1)) / 100.0 if match else (0.0 if samples else 1.0)
            if samples:
                return {
                    "host": host,
                    "latency_ms": round(statistics.mean(samples), 2),
                    "jitter_ms": jitter_ms(samples),
                    "loss": loss,
                }
        except Exception:
            pass
    # TCP fallback (this environment may block ICMP)
    for _ in range(count):
        start = time.time()
        try:
            sock = socket.create_connection((host, 443), timeout=2)
            sock.close()
            samples.append((time.time() - start) * 1000.0)
        except OSError:
            lost += 1
    if not samples:
        return {"host": host, "latency_ms": None, "jitter_ms": None, "loss": 1.0}
    return {
        "host": host,
        "latency_ms": round(statistics.mean(samples), 2),
        "jitter_ms": jitter_ms(samples),
        "loss": lost / float(count),
    }


def measure_latency(hosts):
    return [_ping_host(host) for host in hosts]


def _download_mbps(nbytes, timeout=25):
    url = "https://speed.cloudflare.com/__down?bytes=%d" % int(nbytes)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    start = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        got = 0
        while True:
            chunk = resp.read(64 * 1024)
            if not chunk:
                break
            got += len(chunk)
    elapsed = max(time.time() - start, 0.001)
    return round((got * 8) / elapsed / 1e6, 2), got


def _upload_mbps(nbytes, timeout=25):
    payload = os.urandom(int(nbytes))
    req = urllib.request.Request(
        "https://speed.cloudflare.com/__up",
        data=payload,
        method="POST",
        headers={"User-Agent": UA, "Content-Type": "application/octet-stream"},
    )
    start = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        resp.read()
    elapsed = max(time.time() - start, 0.001)
    return round((len(payload) * 8) / elapsed / 1e6, 2)


def run_speedtest(cfg):
    down_n = int(cfg.get("speedtest_download_bytes") or 1500000)
    up_n = int(cfg.get("speedtest_upload_bytes") or 400000)
    down, got = _download_mbps(down_n)
    up = _upload_mbps(up_n)
    result = {
        "download_mbps": down,
        "upload_mbps": up,
        "download_bytes": got,
        "upload_bytes": up_n,
        "at": int(time.time()),
    }
    _SPEED["at"] = time.time()
    _SPEED["result"] = result
    return result


def cached_speedtest(cfg):
    hours = float(cfg.get("speedtest_interval_hours") or 3)
    interval = max(0.25, hours) * 3600
    if should_run_speedtest(_SPEED["at"], interval_s=interval):
        try:
            return run_speedtest(cfg)
        except Exception as exc:
            if _SPEED["result"]:
                stale = dict(_SPEED["result"])
                stale["error"] = str(exc)
                return stale
            return {"error": str(exc)}
    return _SPEED["result"]


def collect_internet(cfg):
    cfg = cfg or {}
    link = link_status()
    if not link.get("up"):
        return not_connected("internet", "no default route / link down")
    metrics = {
        "up": True,
        "iface": link.get("iface"),
        "kind": link.get("kind"),
    }
    try:
        info = lookup_public(cfg.get("ip_lookup"))
        metrics.update(info)
    except Exception as exc:
        metrics["public_ip"] = None
        metrics["isp"] = None
        metrics["ip_error"] = str(exc)
    hosts = cfg.get("ping_hosts") or ["1.1.1.1", "8.8.8.8", "google.com"]
    try:
        metrics["latency"] = measure_latency(hosts)
    except Exception as exc:
        metrics["latency"] = []
        metrics["latency_error"] = str(exc)
    try:
        metrics["speedtest"] = cached_speedtest(cfg)
    except Exception as exc:
        metrics["speedtest"] = {"error": str(exc)}
    isp = metrics.get("isp") or "unknown ISP"
    detail = "%s via %s" % (isp, metrics.get("kind") or metrics.get("iface") or "link")
    return ok("internet", detail, metrics)
