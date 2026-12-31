# NodeWatch

A small, read-only dashboard for the machines and links you care about, meant to run on a Mac and be opened from any device on the same network (phone or Chrome).

- **Bitcoin** — local Bitcoin Core over RPC (cookie auth), or the free mempool.space API
- **Ethereum** — Helios light client when it is installed, otherwise a free public RPC
- **Internet** — link, public IP / ISP, latency, and a light periodic speed test
- **Starlink** — optional dish stats when `192.168.100.1:9200` answers
- **Hotspot** — Pixel over read-only `adb`
- **GitHub** — `m-fin` Actions, open PRs, and recent pushes (`gh` if logged in, otherwise the public API)

Python standard library only. No paid APIs. Secrets stay in Bitcoin’s cookie / `bitcoin.conf` and are never written to this repo or served by the dashboard. If a source is down, that panel shows **not connected** and the others keep working.

The original CLI snapshot is still there (`nodewatch`, `--watch`, `--json`, `--menubar`).

## What each panel shows

| Panel | Fields |
| --- | --- |
| Bitcoin | Sync %, block height vs network tip, peers, verification progress, ETA while catching up, disk used, mempool size. Falls back to mempool.space if the local node is down. |
| Ethereum | Latest block, execution sync, consensus slot/status, gas / base fee, and which source is used (Helios, local mainnet RPC, or PublicNode). Helios listens on `127.0.0.1:8546` so it does not collide with Anvil/Hardhat on 8545. A local RPC is trusted only when `chainId` is 1 and the client is not anvil/hardhat/ganache. |
| Internet | Up/down, interface, public IP, ISP name, city, latency and jitter to a few hosts, download/upload from a small Cloudflare speed test every few hours. |
| Starlink | Shown only when the dish gRPC port is reachable: PoP ping, drop rate, throughput, obstruction, uptime, software. |
| Hotspot | Battery, charging, operator / network type, signal, tethering on/off, data counters if `dumpsys netstats` exposes them. |
| GitHub | Latest Actions runs, open PRs, recent pushes for `m-fin`. |

## Install on macOS (one command)

```sh
curl -fsSL https://raw.githubusercontent.com/m-fin/nodewatch/main/install.sh | sh
```

From a clone of this repo:

```sh
git clone https://github.com/m-fin/nodewatch.git
cd nodewatch
./install.sh
```

That will:

1. Copy NodeWatch to `~/.local/share/nodewatch` and put `nodewatch` in `~/.local/bin`
2. Write `~/.config/nodewatch/config.json` if it does not exist (no secrets)
3. Install a launchd agent `com.mfin.nodewatch` that serves the dashboard on port **8787**

Open:

- [http://localhost:8787](http://localhost:8787) on the Mac
- `http://<Mac-LAN-IP>:8787` from a phone on the same Wi-Fi

Until this branch is merged, run `./install.sh` from the clone instead of the `curl | sh` line.

### Manual steps that install cannot do for you

1. **Bitcoin Core** must be running with RPC on `127.0.0.1` (cookie auth is enough). Default datadir: `~/Library/Application Support/Bitcoin`. Pruned nodes are fine.
2. **Pixel hotspot:** enable USB debugging, plug in or use wireless debugging, confirm ` /opt/homebrew/bin/adb devices ` lists serial `28271FDH200B26`. NodeWatch only runs read-only `dumpsys` / `getprop` / `get-state`. It never taps the screen or changes settings.
3. **Helios (optional, recommended):**  
   ```sh
   curl -fsSL https://raw.githubusercontent.com/a16z/helios/master/heliosup/install | bash
   heliosup
   ```
   If `~/.helios/bin/helios` exists, the dashboard starts it on port **8546** with the free PublicNode execution RPC. Port 8545 is left alone for Anvil/Hardhat. A local RPC is used only when it is Ethereum mainnet (`chainId` 1). Otherwise the panel falls back to PublicNode and says so. Helios needs almost no disk.
4. **Starlink:** dish stats need the Mac to reach `192.168.100.1`. On Google Fiber the Starlink panel stays **not connected**, which is expected.
5. **GitHub:** public data works with no token. For private repos or a higher rate limit, `gh auth login` as `m-fin`. NodeWatch does not create tokens.
6. Allow incoming connections on port 8787 if the macOS firewall asks. The dashboard has no login; keep it on your LAN.

Config lives in `~/.config/nodewatch/config.json`. Useful keys: `port`, `hotspot.serial`, `internet.speedtest_interval_hours` (default 3), `github.user`, `ethereum.helios_port` (default 8546), `ethereum.helios_rpc`. Re-running `./install.sh` moves an old `helios_rpc` of `http://127.0.0.1:8545` to 8546.

Logs: `~/.config/nodewatch/nodewatch.log` and `nodewatch.err`.

Unload the agent:

```sh
launchctl bootout gui/$(id -u)/com.mfin.nodewatch
```

## CLI

```sh
nodewatch              # Bitcoin snapshot
nodewatch --watch 30
nodewatch --json
nodewatch --menubar
nodewatch --serve      # dashboard in the foreground
nodewatch --serve --port 8787
```

## Tests

```sh
python3 -m unittest discover -s tests -t . -v
```

## Safety

- Bitcoin: read-only RPC (`getblockchaininfo`, `getnetworkinfo`, `getmempoolinfo`, …)
- Ethereum: read-only JSON-RPC; `eth_send*` is refused
- Hotspot: allowlisted `adb` reads only
- Starlink: `get_status` only
- Speed test: ~1.5 MB down + 0.4 MB up on the configured interval

## License

MIT
