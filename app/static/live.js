let liveTimerSec = 0;
let livePaused = false;
let lastReactionId = 0;
let lastPlayerId = null;
const liveSig = {};

const EMOJI_MAP = { fire: "🔥", clap: "👏", wow: "😮", heart: "❤️", six: "6️⃣" };

function fmt(n) {
  return "₹" + Number(n).toLocaleString("en-IN");
}

function patchHtml(id, sig, html) {
  if (liveSig[id] === sig) return false;
  liveSig[id] = sig;
  const el = document.getElementById(id);
  if (el) el.innerHTML = html;
  return true;
}

function patchText(id, sig, text) {
  if (liveSig[id] === sig) return;
  liveSig[id] = sig;
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

function toggleHidden(id, sig, hidden) {
  const key = id + ":vis";
  if (liveSig[key] === sig) return;
  liveSig[key] = sig;
  const el = document.getElementById(id);
  if (el) el.classList.toggle("hidden", hidden);
}

function tickLiveTimer() {
  const el = document.getElementById("live-timer");
  if (!el) return;
  if (livePaused) {
    el.textContent = "PAUSED";
    el.classList.add("paused-frozen");
    return;
  }
  el.classList.remove("paused-frozen");
  el.textContent = liveTimerSec > 0 ? liveTimerSec + "s" : "—";
}

function renderCounts(data) {
  const c = data.counts;
  if (!c) return;
  patchHtml(
    "auction-counts",
    JSON.stringify(c),
    `<span><strong>${c.total}</strong> registered</span>
    <span><strong>${c.remaining}</strong> left to sell</span>
    <span><strong>${c.sold}</strong> sold</span>
    <span><strong>${c.unsold}</strong> unsold</span>`
  );
}

function renderSaleBanner(data) {
  const sale = data.last_sale;
  const onLot = data.current_player;
  const el = document.getElementById("sale-banner");
  if (!el) return;
  if (!sale || onLot) {
    toggleHidden("sale-banner", "sale-off", true);
    return;
  }
  toggleHidden("sale-banner", "sale-on", false);
  const html =
    sale.result === "sold"
      ? `🎉 <strong>${sale.player_name}</strong> → <strong>${sale.team_name}</strong> for ${fmt(sale.amount)}`
      : `<strong>${sale.player_name}</strong> — unsold`;
  patchHtml("sale-banner", "sale-" + JSON.stringify(sale), html);
}

function renderSoldHistory(data) {
  const hist = data.sold_bid_history || [];
  const hide = !hist.length || data.current_player;
  toggleHidden("sold-history-panel", "soldhist-" + hide, hide);
  if (hide) return;
  patchHtml(
    "sold-history-panel",
    JSON.stringify(hist),
    `<h3 class="live-section-title small">Bids on last sold player</h3><ul class="bid-history-list">${hist
      .map((b) => `<li><span class="bh-team">${b.team_name}</span> <span class="bh-amt">${fmt(b.amount)}</span></li>`)
      .join("")}</ul>`
  );
}

function renderLot(data) {
  const st = data.state || {};
  const p = data.current_player;
  const live = data.settings?.auction_status === "live";

  liveTimerSec = Number(data.timer_seconds) || 0;
  livePaused = !!st.paused;

  const panel = document.getElementById("lot-panel");
  if (!panel) return;

  let html;
  let sig;
  if (!live) {
    const ended = data.settings?.auction_status === "ended";
    html = ended
      ? '<p class="lot-name">Auction finished</p><p class="muted">See home page for full message.</p>'
      : '<p class="lot-name">YPL Auction</p><p class="muted">Waiting for organiser to start…</p>';
    sig = "lot-" + (ended ? "end" : "wait");
  } else if (!p) {
    html = '<p class="live-now-pill">LIVE</p><p class="muted">Waiting for next player…</p>';
    sig = "lot-between";
  } else {
    const bid = st.current_bid || p.base_price;
    const pausedHtml = livePaused ? '<p class="paused-banner">Timer paused</p>' : "";
    html = `
    <p class="live-now-pill">NOW BIDDING</p>
    ${pausedHtml}
    <p class="lot-name">${p.name}</p>
    <p class="bid-line">${fmt(bid)}${data.high_team_name ? " · " + data.high_team_name + " leads" : ""}</p>
    <p class="timer" id="live-timer">—</p>`;
    sig = `lot-${p.id}-${bid}-${livePaused}`;
  }
  if (patchHtml("lot-panel", sig, html)) tickLiveTimer();
}

function renderBidHistory(data) {
  const p = data.current_player;
  if (!p) {
    patchHtml("live-bid-history", "empty", "");
    return;
  }
  const bids = data.recent_bids || [];
  const st = data.state || {};
  const bid = st.current_bid || p.base_price;
  const rows = bids.length
    ? bids
        .map(
          (b) =>
            `<li><span class="bh-team">${b.team_name}</span> <span class="bh-amt">${fmt(b.amount)}</span></li>`
        )
        .join("")
    : '<li class="muted">No bids yet</li>';
  patchHtml(
    "live-bid-history",
    `bh-${p.id}-${bid}-${bids.length}`,
    `<h3 class="live-section-title small">Live bids</h3><ul class="bid-history-list">${rows}</ul>
    <p class="bid-line center">Current ${fmt(bid)}${data.high_team_name ? " · " + data.high_team_name : ""}</p>`
  );
}

function renderTeamBoard(data) {
  const board = data.team_board || [];
  const html = board
    .map((t) => {
      const mem = (t.members || [])
        .map((m) => {
          const tag = m.is_icon ? " <span class='icon-tag'>★ icon</span>" : "";
          const price = m.is_icon ? "" : m.sold_price ? " " + fmt(m.sold_price) : "";
          return `<li>${m.name}${tag}${price}</li>`;
        })
        .join("");
      const tc = t.team_id ? ` team-theme-${t.team_id}` : "";
      return `<div class="team-board-tile${tc}">
        <h4>${t.display_name}</h4>
        <p><strong>${t.squad_count}</strong> / ${t.squad_max} in squad · Spent ${fmt(t.spent)}</p>
        <p>Left ${fmt(t.purse_remaining)}</p>
        <ul class="team-board-roster">${mem || "<li class='muted'>No players yet</li>"}</ul>
      </div>`;
    })
    .join("");
  patchHtml("team-board", JSON.stringify(board), html);
}

function renderReactionsUi(data) {
  const wrap = document.getElementById("reactions-bar-wrap");
  if (!wrap) return;
  const st = data.settings || {};
  const on = Number(st.reactions_enabled ?? 1) === 1;
  const show = on && st.auction_status === "live";
  wrap.classList.toggle("hidden", !show);
}

function renderEnded(data) {
  if (!data.auction_ended) {
    toggleHidden("auction-ended-banner", "end-off", true);
    return;
  }
  const c = data.counts || {};
  toggleHidden("auction-ended-banner", "end-on", false);
  patchHtml(
    "auction-ended-banner",
  `end-${c.sold}-${c.unsold}`,
    `<strong>Auction complete</strong> — ${c.sold || 0} sold · ${c.unsold || 0} unsold`
  );
}

async function sendReaction(emojiKey) {
  try {
    const r = await fetch("/api/react", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ emoji_key: emojiKey }),
    });
    if (r.ok) spawnReactionFloat(emojiKey);
  } catch (e) {}
}

function spawnReactionFloat(emojiKey) {
  const layer = document.getElementById("reactions-layer");
  if (!layer) return;
  const node = document.createElement("span");
  node.className = "cheer-pop";
  node.textContent = EMOJI_MAP[emojiKey] || "✨";
  node.style.left = 15 + Math.random() * 70 + "%";
  layer.appendChild(node);
  setTimeout(() => node.remove(), 2300);
}

function bindReactionButtons() {
  const bar = document.getElementById("reactions-bar");
  if (!bar || bar.dataset.bound) return;
  bar.dataset.bound = "1";
  bar.querySelectorAll("button[data-emoji]").forEach((btn) => {
    btn.addEventListener("click", () => sendReaction(btn.dataset.emoji));
  });
}

function trackRecentReactions(data) {
  const list = data.recent_reactions || [];
  if (!list.length) return;
  const maxId = Math.max(...list.map((r) => r.id));
  if (lastReactionId === 0) {
    lastReactionId = maxId;
    return;
  }
  for (const r of list) {
    if (r.id > lastReactionId) {
      lastReactionId = r.id;
      spawnReactionFloat(r.emoji_key);
    }
  }
}

async function poll() {
  try {
    const r = await fetch("/api/live", { credentials: "same-origin", cache: "no-store" });
    const data = await r.json();
    renderCounts(data);
    renderSaleBanner(data);
    renderSoldHistory(data);
    renderLot(data);
    renderBidHistory(data);
    renderTeamBoard(data);
    renderReactionsUi(data);
    renderEnded(data);
    trackRecentReactions(data);
    bindReactionButtons();
    tickLiveTimer();
    const pid = data.current_player?.id;
    if (pid !== lastPlayerId) lastPlayerId = pid;
  } catch (e) {}
}

setInterval(tickLiveTimer, 250);
setInterval(poll, 500);
poll();