"""Ethereum panel: Helios light client if present, otherwise free public RPC."""
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

from nw.status import not_connected, ok
from nw.util import UA, http_json, which

_HELIOS_PROC = None
_HELIOS_TRIED = 0


def wei_to_gwei(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = int(value, 16) if value.startswith("0x") else int(value)
    return round(value / 1e9, 3)


def hex_int(value):
    if value is None:
        return None
    if isinstance(value, int):
        return value
    return int(value, 16) if str(value).startswith("0x") else int(value)


def eth_rpc(url, method, params=None, timeout=6):
    if method.startswith("eth_send") or method in ("eth_sign", "personal_sign"):
        raise RuntimeError("refusing write RPC %s" % method)
    payload = json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": method, "params": params or [],
    }).encode()
    req = urllib.request.Request(url, data=payload, headers={
        "Content-Type": "application/json",
        "User-Agent": UA,
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode())
    if body.get("error"):
        raise RuntimeError(str(body["error"]))
    return body.get("result")


def beacon_sync(base):
    if not base:
        return None
    data = http_json(base.rstrip("/") + "/eth/v1/node/syncing", timeout=6)
    return (data or {}).get("data") if isinstance(data, dict) else None


def find_helios(cfg):
    explicit = (cfg or {}).get("helios_bin")
    candidates = []
    if explicit:
        candidates.append(os.path.expanduser(explicit))
    found = which("helios")
    if found:
        candidates.append(found)
    candidates.append(str(Path.home() / ".helios" / "bin" / "helios"))
    for path in candidates:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def helios_alive(url):
    try:
        version = eth_rpc(url, "web3_clientVersion", timeout=2)
        return True, version
    except Exception:
        try:
            eth_rpc(url, "eth_blockNumber", timeout=2)
            return True, "local RPC"
        except Exception:
            return False, None


def maybe_start_helios(cfg):
    """Start Helios on localhost if the binary exists and nothing is already serving."""
    global _HELIOS_PROC, _HELIOS_TRIED
    cfg = cfg or {}
    if not cfg.get("start_helios", True):
        return
    url = cfg.get("helios_rpc") or "http://127.0.0.1:8545"
    alive, _ = helios_alive(url)
    if alive:
        return
    binary = find_helios(cfg)
    if not binary:
        return
    now = time.time()
    if _HELIOS_PROC and _HELIOS_PROC.poll() is None:
        return
    if now - _HELIOS_TRIED < 60:
        return
    _HELIOS_TRIED = now
    public = cfg.get("public_rpc") or "https://ethereum-rpc.publicnode.com"
    log_path = Path.home() / ".config" / "nodewatch" / "helios.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log = open(log_path, "ab")
    except OSError:
        log = subprocess.DEVNULL
    try:
        _HELIOS_PROC = subprocess.Popen(
            [
                binary, "ethereum",
                "--execution-rpc", public,
                "--rpc-bind-ip", "127.0.0.1",
                "--rpc-port", "8545",
            ],
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
    except OSError:
        _HELIOS_PROC = None


def _read_chain(url):
    block_hex = eth_rpc(url, "eth_blockNumber")
    gas = eth_rpc(url, "eth_gasPrice")
    syncing = eth_rpc(url, "eth_syncing")
    latest = eth_rpc(url, "eth_getBlockByNumber", ["latest", False]) or {}
    try:
        tip = eth_rpc(url, "eth_maxPriorityFeePerGas")
    except Exception:
        tip = None
    try:
        version = eth_rpc(url, "web3_clientVersion")
    except Exception:
        version = None
    base_fee = latest.get("baseFeePerGas") if isinstance(latest, dict) else None
    return {
        "block": hex_int(block_hex),
        "gas_wei": hex_int(gas) if gas is not None else None,
        "gas_gwei": wei_to_gwei(gas),
        "base_fee_gwei": wei_to_gwei(base_fee) if base_fee else None,
        "priority_fee_gwei": wei_to_gwei(tip) if tip else None,
        "syncing": bool(syncing) if syncing is not False else False,
        "sync_detail": syncing if isinstance(syncing, dict) else None,
        "block_time": hex_int(latest.get("timestamp")) if isinstance(latest, dict) else None,
        "client": version,
    }


def collect_ethereum(cfg):
    cfg = cfg or {}
    helios_url = cfg.get("helios_rpc") or "http://127.0.0.1:8545"
    public_url = cfg.get("public_rpc") or "https://ethereum-rpc.publicnode.com"
    beacon = cfg.get("beacon_api") or "https://ethereum-beacon-api.publicnode.com"

    try:
        maybe_start_helios(cfg)
    except Exception:
        pass

    source = None
    chain = None
    errors = []
    alive, version = helios_alive(helios_url)
    if alive:
        try:
            chain = _read_chain(helios_url)
            source = "helios" if version and "helios" in str(version).lower() else "local RPC"
            chain["client"] = version or chain.get("client")
        except Exception as exc:
            errors.append("helios: %s" % exc)

    if chain is None:
        try:
            chain = _read_chain(public_url)
            source = "public RPC"
        except Exception as exc:
            errors.append("public RPC: %s" % exc)

    consensus = None
    try:
        consensus = beacon_sync(beacon)
    except Exception as exc:
        errors.append("beacon: %s" % exc)

    if chain is None:
        return not_connected("ethereum", "; ".join(errors) or "no Ethereum RPC")

    metrics = dict(chain)
    metrics["source"] = source
    if consensus:
        metrics["consensus_syncing"] = consensus.get("is_syncing")
        metrics["consensus_slot"] = int(consensus["head_slot"]) if consensus.get("head_slot") else None
        metrics["consensus_optimistic"] = consensus.get("is_optimistic")
        metrics["el_offline"] = consensus.get("el_offline")
    else:
        metrics["consensus_syncing"] = None
        metrics["consensus_slot"] = None

    if source == "helios":
        detail = "Helios light client"
    elif source == "local RPC":
        detail = "local Ethereum RPC"
    else:
        detail = "read-only public RPC (Helios not running)"
    if metrics.get("syncing"):
        detail += ", execution syncing"
    elif metrics.get("consensus_syncing"):
        detail += ", consensus syncing"
    else:
        detail += ", synced"
    return ok("ethereum", detail, metrics)
