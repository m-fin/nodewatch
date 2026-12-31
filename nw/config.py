"""Load dashboard config from ~/.config/nodewatch/config.json, with Mac-friendly defaults."""
import json
import os
from copy import deepcopy
from pathlib import Path

DEFAULTS = {
    "port": 8787,
    "bind": "0.0.0.0",
    "poll_seconds": 15,
    "bitcoin": {
        "datadir": "~/Library/Application Support/Bitcoin",
        "binary_dir": "~/Bitcoin/current/bin",
        "rpc_url": "http://127.0.0.1:8332",
    },
    "ethereum": {
        "helios_rpc": "http://127.0.0.1:8545",
        "public_rpc": "https://ethereum-rpc.publicnode.com",
        "beacon_api": "https://ethereum-beacon-api.publicnode.com",
        "start_helios": True,
        "helios_bin": "",
    },
    "internet": {
        "speedtest_interval_hours": 3,
        "speedtest_download_bytes": 1500000,
        "speedtest_upload_bytes": 400000,
        "ping_hosts": ["1.1.1.1", "8.8.8.8", "google.com"],
        "ip_lookup": "https://ipinfo.io/json",
    },
    "starlink": {
        "host": "192.168.100.1",
        "port": 9200,
    },
    "hotspot": {
        "adb": "/opt/homebrew/bin/adb",
        "serial": "28271FDH200B26",
    },
    "github": {
        "user": "m-fin",
        "cache_seconds": 300,
    },
}


def config_path():
    env = os.environ.get("NODEWATCH_CONFIG")
    if env:
        return Path(env)
    return Path.home() / ".config" / "nodewatch" / "config.json"


def _merge(base, overlay):
    out = deepcopy(base)
    for key, value in (overlay or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path=None):
    cfg = deepcopy(DEFAULTS)
    p = Path(path) if path else config_path()
    try:
        data = json.loads(p.read_text())
        if isinstance(data, dict):
            cfg = _merge(cfg, data)
    except (OSError, ValueError):
        pass
    return cfg


def write_default_config(path=None):
    p = Path(path) if path else config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        p.write_text(json.dumps(DEFAULTS, indent=2) + "\n")
    return p
