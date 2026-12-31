"""Ethereum panel: Helios light client if present, otherwise free public RPC."""
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from nw.status import not_connected, ok
from nw.util import UA, http_json, which

_HELIOS_PROC = None
_HELIOS_TRIED = 0

DEFAULT_HELIOS_PORT = 8546
DEV_CLIENT_MARKERS = ("anvil", "hardhat", "ganache", "foundry")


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


def is_dev_client(version):
    text = str(version or "").lower()
    return any(marker in text for marker in DEV_CLIENT_MARKERS)


def helios_port(cfg):
    cfg = cfg or {}
    if cfg.get("helios_port") not in (None, ""):
        return int(cfg["helios_port"])
    parsed = urlparse(cfg.get("helios_rpc") or "")
    # 8545 is the common Anvil/Hardhat port; keep Helios off it unless asked.
    if parsed.port and parsed.port != 8545:
        return int(parsed.port)
    return DEFAULT_HELIOS_PORT


def helios_url(cfg):
    cfg = cfg or {}
    if cfg.get("helios_rpc"):
        return cfg["helios_rpc"]
    return "http://127.0.0.1:%s" % helios_port(cfg)


def dedicated_helios_url(cfg):
    return "http://127.0.0.1:%s" % helios_port(cfg)


def client_version(url):
    try:
        return eth_rpc(url, "web3_clientVersion", timeout=2)
    except Exception:
        return None


def trusted_mainnet_rpc(url):
    """Trust a local RPC only when it is Ethereum mainnet and not a dev chain."""
    try:
        version = client_version(url)
        chain_hex = eth_rpc(url, "eth_chainId", timeout=2)
        chain_id = hex_int(chain_hex)
    except Exception as exc:
        return False, "no RPC at %s (%s)" % (url, exc)
    if is_dev_client(version):
        return False, "%s is a local dev chain (%s)" % (url, version)
    if chain_id != 1:
        return False, "%s chainId %s is not Ethereum mainnet" % (url, chain_id)
    return True, version or "local RPC"


def maybe_start_helios(cfg):
    """Start Helios on the dedicated localhost port if the binary exists."""
    global _HELIOS_PROC, _HELIOS_TRIED
    cfg = cfg or {}
    if not cfg.get("start_helios", True):
        return
    url = dedicated_helios_url(cfg)
    trusted, _ = trusted_mainnet_rpc(url)
    if trusted:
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
    port = str(helios_port(cfg))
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
                "--rpc-port", port,
            ],
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
    except OSError:
        _HELIOS_PROC = None
        return
    deadline = time.time() + 8
    while time.time() < deadline:
        trusted, _ = trusted_mainnet_rpc(url)
        if trusted:
            return
        if _HELIOS_PROC.poll() is not None:
            return
        time.sleep(0.4)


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
    try:
        chain_id = hex_int(eth_rpc(url, "eth_chainId"))
    except Exception:
        chain_id = None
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
        "chain_id": chain_id,
        "rpc_url": url,
    }


def _local_candidates(cfg):
    urls = []
    configured = helios_url(cfg)
    dedicated = dedicated_helios_url(cfg)
    for url in (configured, dedicated, "http://127.0.0.1:8545"):
        if url and url not in urls:
            urls.append(url)
    return urls


def collect_ethereum(cfg):
    cfg = cfg or {}
    public_url = cfg.get("public_rpc") or "https://ethereum-rpc.publicnode.com"
    beacon = cfg.get("beacon_api") or "https://ethereum-beacon-api.publicnode.com"

    try:
        maybe_start_helios(cfg)
    except Exception:
        pass

    source = None
    chain = None
    errors = []
    skipped = []
    for url in _local_candidates(cfg):
        trusted, reason = trusted_mainnet_rpc(url)
        if not trusted:
            if reason and "no RPC" not in reason:
                skipped.append(reason)
            continue
        try:
            chain = _read_chain(url)
            version = chain.get("client") or reason
            source = "helios" if version and "helios" in str(version).lower() else "local RPC"
            chain["client"] = version or chain.get("client")
            break
        except Exception as exc:
            errors.append("%s: %s" % (url, exc))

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
    if skipped:
        metrics["skipped_local"] = skipped
    if consensus:
        metrics["consensus_syncing"] = consensus.get("is_syncing")
        metrics["consensus_slot"] = int(consensus["head_slot"]) if consensus.get("head_slot") else None
        metrics["consensus_optimistic"] = consensus.get("is_optimistic")
        metrics["el_offline"] = consensus.get("el_offline")
    else:
        metrics["consensus_syncing"] = None
        metrics["consensus_slot"] = None

    if source == "helios":
        detail = "Helios light client on %s" % (chain.get("rpc_url") or dedicated_helios_url(cfg))
    elif source == "local RPC":
        detail = "local Ethereum mainnet RPC"
    else:
        detail = "PublicNode read-only RPC"
        if skipped:
            detail += " (ignored %s)" % skipped[0]
        elif not find_helios(cfg):
            detail += " (Helios not running)"
    if metrics.get("syncing"):
        detail += ", execution syncing"
    elif metrics.get("consensus_syncing"):
        detail += ", consensus syncing"
    else:
        detail += ", synced"
    return ok("ethereum", detail, metrics)
