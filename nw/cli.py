"""CLI: original Bitcoin snapshot flags, plus --serve for the LAN dashboard."""
import argparse
import json
import sys
import time

from nw import VERSION
from nw.bitcoin import snapshot
from nw.config import load_config
from nw.server import serve
from nw.util import human_bytes


def fnum(n):
    if n is None:
        return "?"
    try:
        return "{:,}".format(n)
    except (TypeError, ValueError):
        return str(n)


def ago(ts):
    if not ts:
        return "?"
    seconds = int(time.time() - ts)
    if seconds < 90:
        return "%d s ago" % seconds
    if seconds < 5400:
        return "%d min ago" % (seconds // 60)
    return "%.1f h ago" % (seconds / 3600)


def fee_line(fees):
    if not fees:
        return "unavailable"
    parts = []
    for key, label in (("fastestFee", "fast"), ("halfHourFee", "30 min"), ("hourFee", "1 h"), ("economyFee", "economy")):
        if key in fees:
            parts.append("%s %s" % (label, fees[key]))
    return " | ".join(parts) + " sat/vB" if parts else "unavailable"


def render(data, peers=False):
    lines = []
    local = data["source"] == "local node"
    lines.append("NodeWatch %s   %s" % (VERSION, time.strftime("%a %b %d %Y, %I:%M %p %Z")))
    lines.append("Source:        %s" % data["source"])
    if local:
        synced = not data.get("initialblockdownload")
        prog = (data.get("verificationprogress") or 0) * 100
        lines.append("Node:          %s  %s" % ((data.get("version") or "").strip("/"), data.get("chain") or ""))
        lines.append("Node block:    %s of %s headers  (%.2f%% verified, %s)" % (
            fnum(data.get("blocks")), fnum(data.get("headers")), prog, "synced" if synced else "catching up"))
        if data.get("network_height"):
            behind = data["network_height"] - (data.get("blocks") or 0)
            lines.append("Network tip:   %s%s" % (
                fnum(data["network_height"]),
                ("  (%s behind)" % fnum(behind)) if behind > 0 else "  (up to date)"))
        if data.get("pruned"):
            lines.append("Pruned:        yes, keeps blocks from height %s" % fnum(data.get("pruneheight")))
        lines.append("Peers:         %s (%s in, %s out)" % (
            data.get("connections", "?"), data.get("connections_in", "?"), data.get("connections_out", "?")))
        lines.append("Node disk:     %s" % human_bytes(data.get("size_on_disk")))
    else:
        lines.append("Local node:    %s" % data.get("local_node", "not found"))
        lines.append("Block height:  %s" % fnum(data.get("blocks")))
    if data.get("block_time"):
        extra = ""
        if data.get("tip_tx_count"):
            extra = "  (%s tx%s)" % (
                fnum(data["tip_tx_count"]),
                (", " + data["tip_pool"]) if data.get("tip_pool") else "")
        lines.append("Last block:    %s%s" % (ago(data["block_time"]), extra))
    if data.get("mempool_tx") is not None:
        lines.append("Mempool:       %s tx, %s" % (fnum(data.get("mempool_tx")), human_bytes(data.get("mempool_bytes"))))
    lines.append("Fees:          %s" % fee_line(data.get("fees") or data.get("node_fees")))
    da = data.get("difficulty_adjustment")
    if da:
        lines.append("Difficulty:    next adjustment %.2f%% in %s blocks" % (
            da.get("difficultyChange", 0), fnum(da.get("remainingBlocks"))))
    if "price_usd" in data:
        lines.append("Price:         $%s" % fnum(data["price_usd"]))
    if peers and data.get("peers"):
        lines.append("")
        lines.append("Peer list:")
        for peer in data["peers"][:25]:
            lines.append("  %-32s %-24s %s %s" % (
                peer["addr"], (peer.get("subver") or "").strip("/"),
                "in " if peer.get("inbound") else "out",
                ("%s ms" % peer["ping_ms"]) if peer.get("ping_ms") is not None else ""))
    if data.get("errors"):
        lines.append("Note:          some public lookups failed: %s" % ", ".join(data["errors"]))
    return "\n".join(lines)


def menubar(data):
    local = data["source"] == "local node"
    fees = data.get("fees") or data.get("node_fees") or {}
    fee = fees.get("halfHourFee", fees.get("hourFee", "?"))
    if local:
        if data.get("initialblockdownload"):
            state = "sync %.1f%%" % ((data.get("verificationprogress") or 0) * 100)
        else:
            state = "synced"
        title = "BTC %s | %s | %s sat/vB" % (fnum(data.get("blocks")), state, fee)
    else:
        title = "BTC %s | %s sat/vB" % (fnum(data.get("blocks")), fee)
    return title + "\n---\n" + render(data).replace("\n", " | \n")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="nodewatch",
        description="NodeWatch dashboard and Bitcoin monitor. Serves a LAN dashboard, or prints a Bitcoin snapshot.",
    )
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    parser.add_argument("--menubar", action="store_true", help="menu-bar-friendly output (first line is a short title)")
    parser.add_argument("--watch", "-w", nargs="?", const=30, type=int, metavar="SECONDS",
                        help="refresh every SECONDS (default 30)")
    parser.add_argument("--peers", action="store_true", help="list connected peers (local node only)")
    parser.add_argument("--public", action="store_true", help="skip the local node and use mempool.space only")
    parser.add_argument("--datadir", help="Bitcoin data directory (default: the usual place for this OS)")
    parser.add_argument("--rpc-url", help="RPC URL, default http://127.0.0.1:8332")
    parser.add_argument("--serve", action="store_true", help="serve the multi-node dashboard (default port 8787)")
    parser.add_argument("--port", type=int, help="dashboard port (with --serve)")
    parser.add_argument("--bind", help="dashboard bind address (with --serve, default 0.0.0.0)")
    parser.add_argument("--config", help="path to config.json")
    parser.add_argument("--version", action="version", version="NodeWatch " + VERSION)
    args = parser.parse_args(argv)

    if args.serve:
        cfg = load_config(args.config)
        serve(cfg, host=args.bind, port=args.port)
        return

    cfg = load_config(args.config).get("bitcoin") or {}
    while True:
        data = snapshot(public=args.public, datadir=args.datadir or cfg.get("datadir"),
                        rpc_url=args.rpc_url or cfg.get("rpc_url"), cfg=cfg)
        if args.json:
            text = json.dumps(data, indent=2)
        elif args.menubar:
            text = menubar(data)
        else:
            text = render(data, peers=args.peers)
        if args.watch and sys.stdout.isatty() and not args.json:
            sys.stdout.write("\033[2J\033[H")
        print(text, flush=True)
        if not args.watch:
            break
        try:
            time.sleep(max(5, args.watch))
        except KeyboardInterrupt:
            break
        if args.json:
            print()
