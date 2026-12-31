# NodeWatch

A small Bitcoin node monitor for **Linux and Mac**.

- If your own **Bitcoin Core** node is running, NodeWatch reads it over JSON-RPC (cookie or `rpcuser`/`rpcpassword` from `bitcoin.conf`).
- If no local node answers, it falls back to the free public **mempool.space** API.

It uses only the Python standard library. It makes read-only RPC calls and never touches wallets or keys.

## What it shows

| Line | Local node | Public fallback |
| --- | --- | --- |
| Source | `local node` | `mempool.space (public)` |
| Block height | node block, headers, % verified, synced / catching up, network tip | network block height |
| Pruned | yes/no and prune height | – |
| Peers | connection count (and list with `--peers`) | – |
| Node disk | chain size on disk | – |
| Last block | time since the latest block | time since, tx count, pool |
| Mempool | tx count and size | tx count and vsize |
| Fees | node estimates, plus mempool.space recommended fees | recommended fees (fast / 30 min / 1 h / economy) |
| Difficulty | – | estimated next adjustment |
| Price | BTC/USD from mempool.space | same |

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/m-fin/nodewatch/main/install.sh | sh
```

or from a clone:

```sh
git clone https://github.com/m-fin/nodewatch.git
cd nodewatch
./install.sh
```

This puts `nodewatch` in `~/.local/bin`. Use `PREFIX=/usr/local ./install.sh` for a system-wide install.

A Homebrew formula is in [`Formula/nodewatch.rb`](Formula/nodewatch.rb) for a future tap.

## Use

```sh
nodewatch              # one snapshot
nodewatch --watch 30   # refresh every 30 seconds
nodewatch --menubar    # first line is a short title for menu bar apps (SwiftBar, xbar, BitBar)
nodewatch --json       # JSON for scripts
nodewatch --peers      # include the peer list (local node only)
nodewatch --public     # ignore the local node, use mempool.space
nodewatch --datadir "/path/to/bitcoin/datadir"
```

### Menu bar (SwiftBar / xbar)

Save this as `nodewatch.30s.sh` in your plugin folder and make it executable:

```sh
#!/bin/sh
"$HOME/.local/bin/nodewatch" --menubar
```

The first line (`BTC 982,420 | 1 sat/vB`) becomes the menu bar title; the rest becomes the dropdown.

## Where it looks for the node

1. `$BITCOIN_DATADIR`
2. macOS: `~/Library/Application Support/Bitcoin`; Linux: `~/.bitcoin`
3. `~/Bitcoin`

RPC port comes from `rpcport` in `bitcoin.conf` (default 8332). Override with `--rpc-url`.

## License

MIT
