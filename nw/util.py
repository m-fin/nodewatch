"""Shared HTTP, process, and formatting helpers. Standard library only."""
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from nw import VERSION

UA = "NodeWatch/%s" % VERSION
SECRET_KEYS = {
    "rpcpassword", "rpcuser", "cookie", "password", "token",
    "authorization", "secret", "private_key",
}


def expand(path):
    if not path:
        return None
    return str(Path(os.path.expanduser(str(path))).resolve()) if Path(os.path.expanduser(str(path))).exists() else os.path.expanduser(str(path))


def http_json(url, timeout=8, token=None, data=None, headers=None):
    hdrs = {"User-Agent": UA, "Accept": "application/json"}
    if token:
        hdrs["Authorization"] = "Bearer " + token
    if headers:
        hdrs.update(headers)
    body = None
    if data is not None:
        body = data if isinstance(data, (bytes, bytearray)) else json.dumps(data).encode()
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
    try:
        return json.loads(raw)
    except ValueError:
        return raw.strip()


def http_bytes(url, timeout=20, data=None, method=None, headers=None):
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(), resp.headers


def run(cmd, timeout=8):
    proc = subprocess.run(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=timeout, check=False,
    )
    out = proc.stdout.decode("utf-8", "replace")
    err = proc.stderr.decode("utf-8", "replace")
    return proc.returncode, out, err


def which(name):
    return shutil.which(name)


def scrub(obj):
    if isinstance(obj, dict):
        clean = {}
        for key, value in obj.items():
            if str(key).lower() in SECRET_KEYS:
                continue
            clean[key] = scrub(value)
        return clean
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    return obj


def human_bytes(n):
    if n is None:
        return "?"
    n = float(n)
    for unit in ("B", "kB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return ("%.1f %s" % (n, unit)) if unit != "B" else "%d B" % n
        n /= 1000.0
    return "?"
