const ORDER = ["bitcoin", "ethereum", "internet", "starlink", "hotspot", "github"];

function fmtBytes(n) {
  if (n == null || n === "") return "–";
  n = Number(n);
  const units = ["B", "kB", "MB", "GB", "TB"];
  let i = 0;
  while (n >= 1000 && i < units.length - 1) { n /= 1000; i += 1; }
  return (i === 0 ? n.toFixed(0) : n.toFixed(1)) + " " + units[i];
}

function fmtNum(n) {
  if (n == null || n === "") return "–";
  if (typeof n === "number") return n.toLocaleString();
  return String(n);
}

function fmtEta(sec) {
  if (sec == null) return "–";
  sec = Number(sec);
  if (sec < 90) return Math.round(sec) + " s";
  if (sec < 5400) return Math.round(sec / 60) + " min";
  return (sec / 3600).toFixed(1) + " h";
}

function row(label, value) {
  return `<dt>${label}</dt><dd>${value == null || value === "" ? "–" : value}</dd>`;
}

function bitcoinCard(p) {
  const m = p.metrics || {};
  return `<dl>
    ${row("Source", m.source)}
    ${row("Sync", m.sync_percent != null ? m.sync_percent.toFixed(2) + "%" : (m.source || "").includes("public") ? "public tip" : "–")}
    ${row("Height", fmtNum(m.blocks) + (m.network_tip != null ? " / " + fmtNum(m.network_tip) : ""))}
    ${row("Behind", m.behind != null ? fmtNum(m.behind) + " blocks" : "–")}
    ${row("Verified", m.verification_progress != null ? (m.verification_progress * 100).toFixed(2) + "%" : "–")}
    ${row("ETA", fmtEta(m.eta_seconds))}
    ${row("Peers", m.peers != null ? m.peers : "–")}
    ${row("Disk", fmtBytes(m.disk_bytes))}
    ${row("Mempool", m.mempool_tx != null ? fmtNum(m.mempool_tx) + " tx, " + fmtBytes(m.mempool_bytes) : "–")}
  </dl>`;
}

function ethCard(p) {
  const m = p.metrics || {};
  const sync = m.syncing ? "syncing" : "synced";
  const cons = m.consensus_syncing == null ? "–" : (m.consensus_syncing ? "syncing" : "synced");
  return `<dl>
    ${row("Source", m.source)}
    ${row("Block", fmtNum(m.block))}
    ${row("Execution", sync)}
    ${row("Consensus", cons + (m.consensus_slot != null ? " · slot " + fmtNum(m.consensus_slot) : ""))}
    ${row("Gas", m.gas_gwei != null ? m.gas_gwei + " gwei" : "–")}
    ${row("Base fee", m.base_fee_gwei != null ? m.base_fee_gwei + " gwei" : "–")}
    ${row("Client", m.client || "–")}
  </dl>`;
}

function netCard(p) {
  const m = p.metrics || {};
  const lat = (m.latency || []).map(x => `${x.host}: ${x.latency_ms != null ? x.latency_ms + " ms" : "timeout"}` +
    (x.jitter_ms != null ? ` ± ${x.jitter_ms} ms jitter` : "")).join("<br>");
  const st = m.speedtest || {};
  const speed = st.download_mbps != null
    ? `${st.download_mbps} / ${st.upload_mbps} Mbps`
    : (st.error || "pending");
  return `<dl>
    ${row("Link", m.up ? ((m.kind || m.iface || "up")) : "down")}
    ${row("Public IP", m.public_ip || "–")}
    ${row("ISP", m.isp || "–")}
    ${row("Location", [m.city, m.country].filter(Boolean).join(", ") || "–")}
    ${row("Speed", speed)}
  </dl>
  <div class="muted" style="margin-top:8px">${lat || "latency unavailable"}</div>`;
}

function starlinkCard(p) {
  const m = p.metrics || {};
  return `<dl>
    ${row("PoP ping", m.pop_ping_latency_ms != null ? m.pop_ping_latency_ms.toFixed(1) + " ms" : "–")}
    ${row("Drop rate", m.pop_ping_drop_rate != null ? (m.pop_ping_drop_rate * 100).toFixed(2) + "%" : "–")}
    ${row("Down / up", (m.downlink_mbps != null ? m.downlink_mbps : "–") + " / " + (m.uplink_mbps != null ? m.uplink_mbps : "–") + " Mbps")}
    ${row("Obstructed", m.fraction_obstructed != null ? (m.fraction_obstructed * 100).toFixed(2) + "%" : "–")}
    ${row("Uptime", m.uptime_s != null ? fmtEta(m.uptime_s) : "–")}
    ${row("Software", m.software_version || "–")}
  </dl>`;
}

function hotspotCard(p) {
  const m = p.metrics || {};
  return `<dl>
    ${row("Battery", m.battery_percent != null ? m.battery_percent + "%" : "–")}
    ${row("Charging", m.charging == null ? "–" : (m.charging ? ("yes" + (m.plugged ? " · " + m.plugged : "")) : "no"))}
    ${row("Network", [m.operator, m.network_type].filter(Boolean).join(" · ") || "–")}
    ${row("Signal", m.rsrp != null ? m.rsrp + " dBm RSRP" : (m.rssi != null ? m.rssi + " dBm" : "–"))}
    ${row("Tethering", m.tethering == null ? "–" : (m.tethering ? "on" : "off"))}
    ${row("Data", (m.data_rx_bytes != null || m.data_tx_bytes != null) ? (fmtBytes(m.data_rx_bytes) + " down / " + fmtBytes(m.data_tx_bytes) + " up") : "–")}
  </dl>`;
}

function githubCard(p) {
  const m = p.metrics || {};
  const runs = (m.runs || []).slice(0, 5).map(r =>
    `<li>${r.repo || ""} · ${r.name || "workflow"} · ${r.conclusion || r.status || "?"}</li>`).join("");
  const prs = (m.open_prs || []).slice(0, 5).map(pr =>
    `<li><a href="${pr.url}" target="_blank" rel="noopener">${pr.repo || ""} #${pr.number}</a> ${pr.title || ""}</li>`).join("");
  const pushes = (m.recent_pushes || []).slice(0, 5).map(ps =>
    `<li>${ps.repo || ""} · ${(ps.message || "").split("\n")[0]}</li>`).join("");
  return `<dl>
    ${row("User", m.user)}
    ${row("Source", m.source)}
    ${row("Open PRs", m.open_pr_count)}
  </dl>
  ${runs ? "<div class='muted'>Actions</div><ul>" + runs + "</ul>" : ""}
  ${prs ? "<div class='muted'>Pull requests</div><ul>" + prs + "</ul>" : ""}
  ${pushes ? "<div class='muted'>Pushes</div><ul>" + pushes + "</ul>" : ""}`;
}

const RENDER = {
  bitcoin: bitcoinCard,
  ethereum: ethCard,
  internet: netCard,
  starlink: starlinkCard,
  hotspot: hotspotCard,
  github: githubCard,
};

function card(id, panel) {
  const p = panel || { title: id, status: "not connected", detail: "waiting", ok: false, metrics: {} };
  const body = p.ok ? (RENDER[id] ? RENDER[id](p) : "") : `<p class="detail">${p.detail || "not connected"}</p>`;
  return `<section class="card" id="panel-${id}">
    <h2>${p.title || id}<span class="badge ${p.ok ? "ok" : "off"}">${p.status}</span></h2>
    <p class="detail">${p.ok ? (p.detail || "") : ""}</p>
    ${body}
  </section>`;
}

async function tick() {
  try {
    const res = await fetch("/api/status", { cache: "no-store" });
    const data = await res.json();
    const panels = data.panels || {};
    document.getElementById("grid").innerHTML = ORDER.map(id => card(id, panels[id])).join("");
    const ts = data.time ? new Date(data.time * 1000) : new Date();
    document.getElementById("clock").textContent = ts.toLocaleString();
    document.getElementById("refresh").textContent = "live";
  } catch (err) {
    document.getElementById("refresh").textContent = "offline";
  }
}

tick();
setInterval(tick, 8000);
