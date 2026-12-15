function fmt(n) {
  return "₹" + Number(n).toLocaleString("en-IN");
}

let adminTimerSec = 0;
let adminPaused = false;

function tickAdminTimer() {
  const el = document.getElementById("admin-timer");
  const tag = document.getElementById("admin-paused-tag");
  if (!el) return;
  if (adminPaused) {
    el.textContent = "PAUSED";
    el.classList.add("paused-frozen");
    if (tag) tag.classList.remove("hidden");
    return;
  }
  if (tag) tag.classList.add("hidden");
  el.classList.remove("paused-frozen");
  el.textContent = adminTimerSec > 0 ? adminTimerSec + "s" : "—";
}

function renderTeamsOverview(data, gridId) {
  const grid = document.getElementById(gridId);
  if (!grid) return;
  const squadMax = Number(data.settings?.squad_max) || 16;
  const high = data.high_team_name;
  const bid = Number(data.state?.current_bid) || 0;
  const onLot = !!data.current_player;
  grid.innerHTML = (data.squads || [])
    .map((s) => {
      const t = s.team;
      const leading = onLot && high && high === t.display_name;
      return `<div class="team-overview-tile${leading ? " team-leading" : ""}">
        <h4>${t.display_name}</h4>
        <p><strong>${s.squad_count || 0}</strong> / ${squadMax} · ${fmt(t.purse_remaining)} left</p>
        ${leading ? `<p class="leading-tag">Leading ${fmt(bid)}</p>` : ""}</div>`;
    })
    .join("");
}

function renderAdminLists(data) {
  const el = document.getElementById("live-admin-lists");
  if (!el) return;
  const up = (data.up_next || []).map((p) => p.name).join(", ") || "—";
  const unsold = (data.unsold_list || []).map((p) => p.name).join(", ") || "—";
  el.innerHTML = `<p class="small"><strong>Up next:</strong> ${up}</p>
    <p class="small"><strong>Unsold:</strong> ${unsold}</p>`;
}

async function refreshAdminLive() {
  const feed = document.getElementById("admin-bid-feed");
  try {
    const r = await fetch("/api/live", { credentials: "same-origin", cache: "no-store" });
    const data = await r.json();
    const st = data.state || {};
    const p = data.current_player;

    const nameEl = document.getElementById("admin-player-name");
    const bidEl = document.getElementById("admin-bid-line");
    if (nameEl) nameEl.textContent = p ? p.name : "—";
    if (bidEl) {
      bidEl.textContent = p
        ? fmt(st.current_bid || p.base_price) + (data.high_team_name ? " — " + data.high_team_name : "")
        : "No active lot";
    }

    adminTimerSec = Number(data.timer_seconds) || 0;
    adminPaused = !!st.paused;
    tickAdminTimer();

    if (feed) {
      const bids = data.recent_bids || [];
      feed.innerHTML =
        "<strong class=\"small\">Bids (this player)</strong>" +
        (bids.length
          ? bids.map((b) => `<div>${b.team_name} — ${fmt(b.amount)}</div>`).join("")
          : "<span class=\"muted\">—</span>");
    }

    renderTeamsOverview(data, "admin-teams-grid");
    renderTeamsOverview(data, "live-teams-grid");
    renderAdminLists(data);
    const pill = document.getElementById("auction-status-pill");
    if (pill && data.settings?.auction_status) {
      pill.textContent = data.settings.auction_status.toUpperCase();
      pill.className = "status-pill status-" + data.settings.auction_status;
    }
  } catch (e) {}
}

setInterval(tickAdminTimer, 250);
setInterval(refreshAdminLive, 500);
refreshAdminLive();