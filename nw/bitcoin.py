"""Bitcoin Core RPC (cookie / bitcoin.conf) with mempool.space fallback."""
import base64
import json
import os
import platform
import time
import urllib.error
import urllib.request
from pathlib import Path

from nw.status import not_connected, ok
from nw.util import UA, http_json

PUBLIC_API = os.environ.get("NODEWATCH_API", "https://mempool.space/api")
_PROGRESS = []  # (unix_time, verificationprogress)


class RPCError(Exception):
    pass


class RPC:
    def __init__(self, url, creds, timeout=6):
        self.url = url
        self.timeout = timeout
        self.auth = base64.b64encode(("%s:%s" % creds).encode()).decode()
        self.id = 0

    def call(self, method, *params):
        self.id += 1
        data = json.dumps({
            "jsonrpc": "1.0", "id": self.id, "method": method, "params": list(params),
        }).encode()
        req = urllib.request.Request(self.url, data=data, headers={
            "Authorization": "Basic " + self.auth,
            "Content-Type": "application/json",
            "User-Agent": UA,
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                res = json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise RPCError("RPC authentication failed")
            try:
                res = json.loads(exc.read().decode())
            except Exception:
                raise RPCError("HTTP %s" % exc.code)
        if res.get("error"):
            raise RPCError(str(res["error"].get("message", res["error"])))
        return res["result"]


def default_datadirs(cfg=None):
    home = Path.home()
    dirs = []
    env = os.environ.get("BITCOIN_DATADIR")
    if env:
        dirs.append(Path(env).expanduser())
    if cfg and cfg.get("datadir"):
        dirs.append(Path(os.path.expanduser(cfg["datadir"])))
    system = platform.system()
    if system == "Darwin":
        dirs.append(home / "Library" / "Application Support" / "Bitcoin")
    elif system == "Windows":
        dirs.append(Path(os.environ.get("APPDATA", home)) / "Bitcoin")
    else:
        dirs.append(home / ".bitcoin")
    dirs.append(home / "Bitcoin")
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


def read_conf(datadir):
    conf = {}
    path = Path(datadir) / "bitcoin.conf"
    try:
        for line in path.read_text(errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            conf.setdefault(key.strip(), value.strip())
    except OSError:
        pass
    return conf


def rpc_credentials(datadir, conf):
    if conf.get("rpcuser") and conf.get("rpcpassword"):
        return conf["rpcuser"], conf["rpcpassword"]
    cookie = Path(datadir) / ".cookie"
    try:
        user, password = cookie.read_text().strip().split(":", 1)
        return user, password
    except (OSError, ValueError):
        return None


def find_node(datadir_arg=None, rpc_url=None, cfg=None):
    """Return (RPC, datadir, error) for the first local node that answers."""
    cfg = cfg or {}
    dirs = [Path(os.path.expanduser(datadir_arg))] if datadir_arg else default_datadirs(cfg)
    last_err = None
    for datadir in dirs:
        conf = read_conf(datadir)
        port = conf.get("rpcport") or ("18332" if conf.get("testnet") == "1" else "8332")
        url = rpc_url or cfg.get("rpc_url") or os.environ.get("NODEWATCH_RPC_URL") or "http://127.0.0.1:%s" % port
        creds = rpc_credentials(datadir, conf)
        if not creds:
            continue
        rpc = RPC(url, creds)
        try:
            rpc.call("getblockcount")
            return rpc, datadir, None
        except RPCError as exc:
            last_err = str(exc)
        except (urllib.error.URLError, OSError, ValueError):
            last_err = "no RPC at %s" % url
    return None, None, last_err


def collect_node(rpc, datadir):
    chain = rpc.call("getblockchaininfo")
    net = rpc.call("getnetworkinfo")
    out = {
        "source": "local node",
        "datadir": str(datadir),
        "chain": chain.get("chain"),
        "blocks": chain.get("blocks"),
        "headers": chain.get("headers"),
        "verificationprogress": chain.get("verificationprogress"),
        "initialblockdownload": chain.get("initialblockdownload"),
        "pruned": chain.get("pruned"),
        "pruneheight": chain.get("pruneheight"),
        "bestblockhash": chain.get("bestblockhash"),
        "difficulty": chain.get("difficulty"),
        "size_on_disk": chain.get("size_on_disk"),
        "version": net.get("subversion"),
        "connections": net.get("connections"),
        "connections_in": net.get("connections_in"),
        "connections_out": net.get("connections_out"),
    }
    try:
        mempool = rpc.call("getmempoolinfo")
        out["mempool_tx"] = mempool.get("size")
        out["mempool_bytes"] = mempool.get("bytes")
        out["mempool_min_fee"] = mempool.get("mempoolminfee")
    except Exception:
        pass
    try:
        out["peers"] = [
            {
                "addr": peer.get("addr"),
                "subver": peer.get("subver"),
                "inbound": peer.get("inbound"),
                "ping_ms": round(peer["pingtime"] * 1000) if peer.get("pingtime") is not None else None,
            }
            for peer in rpc.call("getpeerinfo")
        ]
    except Exception:
        pass
    fees = {}
    for label, blocks in (("fastestFee", 1), ("halfHourFee", 3), ("hourFee", 6), ("economyFee", 144)):
        try:
            est = rpc.call("estimatesmartfee", blocks)
            if "feerate" in est:
                fees[label] = round(est["feerate"] * 1e8 / 1000, 1)
        except Exception:
            pass
    out["node_fees"] = fees
    try:
        header = rpc.call("getblockheader", chain["bestblockhash"])
        out["block_time"] = header.get("time")
    except Exception:
        pass
    return out


def collect_public():
    out = {"source": "mempool.space (public)"}
    errors = []

    def get(path):
        try:
            return http_json(PUBLIC_API + path)
        except Exception as exc:
            errors.append("%s: %s" % (path, exc.__class__.__name__))
            return None

    tip = get("/blocks/tip/height")
    if tip is not None:
        try:
            out["blocks"] = int(tip)
        except (TypeError, ValueError):
            pass
    fees = get("/v1/fees/recommended")
    if isinstance(fees, dict):
        out["fees"] = fees
    mempool = get("/mempool")
    if isinstance(mempool, dict):
        out["mempool_tx"] = mempool.get("count")
        out["mempool_bytes"] = mempool.get("vsize")
        out["mempool_total_fee_sat"] = mempool.get("total_fee")
    blocks = get("/v1/blocks")
    if isinstance(blocks, list) and blocks:
        block = blocks[0]
        out["bestblockhash"] = block.get("id")
        out["block_time"] = block.get("timestamp")
        extras = block.get("extras") or {}
        out["tip_tx_count"] = extras.get("tx_count")
        out["tip_pool"] = (extras.get("pool") or {}).get("name")
    diff = get("/v1/difficulty-adjustment")
    if isinstance(diff, dict):
        out["difficulty_adjustment"] = diff
    prices = get("/v1/prices")
    if isinstance(prices, dict) and "USD" in prices:
        out["price_usd"] = prices["USD"]
    if errors:
        out["errors"] = errors
    if out.get("blocks") is None and errors:
        raise OSError("mempool.space unavailable")
    return out


def network_tip():
    try:
        tip = http_json(PUBLIC_API + "/blocks/tip/height")
        return int(tip)
    except Exception:
        return None


def snapshot(public=False, datadir=None, rpc_url=None, cfg=None):
    cfg = cfg or {}
    rpc, found, err = (None, None, "disabled with --public") if public else find_node(datadir, rpc_url, cfg)
    public_data = collect_public()
    if rpc:
        data = collect_node(rpc, found)
        data["network_height"] = public_data.get("blocks")
        if public_data.get("fees"):
            data["fees"] = public_data["fees"]
        elif data.get("node_fees"):
            data["fees"] = data["node_fees"]
        if "price_usd" in public_data:
            data["price_usd"] = public_data["price_usd"]
        if public_data.get("mempool_tx") is not None and data.get("mempool_tx") is None:
            data["mempool_tx"] = public_data["mempool_tx"]
    else:
        data = public_data
        data["local_node"] = "not found" + (" (%s)" % err if err and err != "disabled with --public" else "")
    data["time"] = int(time.time())
    return data


def sync_percent(progress):
    if progress is None:
        return 0.0
    return round(float(progress) * 100.0, 2)


def eta_seconds(samples, progress):
    if progress is None or progress >= 0.9999:
        return None
    if len(samples) < 2:
        return None
    t0, p0 = samples[0]
    t1, p1 = samples[-1]
    dt = t1 - t0
    dp = p1 - p0
    if dt <= 0 or dp <= 0:
        return None
    remaining = max(0.0, 1.0 - float(progress))
    return int(remaining / (dp / dt))


def _record_progress(progress):
    now = time.time()
    if progress is None:
        return list(_PROGRESS)
    _PROGRESS.append((now, float(progress)))
    cutoff = now - 3600
    while _PROGRESS and _PROGRESS[0][0] < cutoff:
        _PROGRESS.pop(0)
    if len(_PROGRESS) > 120:
        del _PROGRESS[:-120]
    return list(_PROGRESS)


def collect_bitcoin(cfg):
    cfg = cfg or {}
    try:
        rpc, datadir, err = find_node(cfg.get("datadir"), cfg.get("rpc_url"), cfg)
    except Exception as exc:
        rpc, datadir, err = None, None, str(exc)

    if rpc:
        try:
            data = collect_node(rpc, datadir)
        except Exception as exc:
            return not_connected("bitcoin", "local RPC failed: %s" % exc)
        tip = network_tip()
        progress = data.get("verificationprogress")
        samples = _record_progress(progress)
        synced = not data.get("initialblockdownload")
        metrics = {
            "source": "local node",
            "version": (data.get("version") or "").strip("/"),
            "chain": data.get("chain"),
            "blocks": data.get("blocks"),
            "headers": data.get("headers"),
            "network_tip": tip if tip is not None else data.get("headers"),
            "behind": None,
            "sync_percent": sync_percent(progress),
            "verification_progress": progress,
            "synced": synced,
            "eta_seconds": None if synced else eta_seconds(samples, progress or 0),
            "peers": data.get("connections"),
            "peers_in": data.get("connections_in"),
            "peers_out": data.get("connections_out"),
            "disk_bytes": data.get("size_on_disk"),
            "mempool_tx": data.get("mempool_tx"),
            "mempool_bytes": data.get("mempool_bytes"),
            "pruned": data.get("pruned"),
            "pruneheight": data.get("pruneheight"),
            "block_time": data.get("block_time"),
        }
        if metrics["network_tip"] is not None and metrics["blocks"] is not None:
            metrics["behind"] = max(0, metrics["network_tip"] - metrics["blocks"])
        detail = "synced" if synced else "catching up"
        return ok("bitcoin", detail, metrics)

    try:
        public = collect_public()
    except Exception as exc:
        return not_connected("bitcoin", "local node unavailable (%s); public fallback failed (%s)" % (err, exc))
    metrics = {
        "source": public.get("source"),
        "blocks": public.get("blocks"),
        "headers": public.get("blocks"),
        "network_tip": public.get("blocks"),
        "behind": 0,
        "sync_percent": None,
        "verification_progress": None,
        "synced": None,
        "eta_seconds": None,
        "peers": None,
        "disk_bytes": None,
        "mempool_tx": public.get("mempool_tx"),
        "mempool_bytes": public.get("mempool_bytes"),
        "pruned": None,
        "block_time": public.get("block_time"),
        "price_usd": public.get("price_usd"),
        "fees": public.get("fees"),
    }
    detail = "local node not connected" + (" (%s)" % err if err else "") + "; showing mempool.space"
    return ok("bitcoin", detail, metrics)
