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
  if (data.auction_ended) return;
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
  if (data.auction_ended || data.settings?.auction_status === "ended") {
    toggleHidden("sale-banner", "sale-off-ended", true);
    return;
  }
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
      .map((b) => teamBidRow(b.amount, b.team_id, b.team_name, esc, fmt))
      .join("")}</ul>`
  );
}

function esc(s) {
  return String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function latestOrganiserMessage(data) {
  const ended = data.settings?.auction_status === "ended";
  const onHome = !!document.getElementById("home-only-banner");
  const endedMsg = (data.settings?.auction_ended_message || "").trim();
  const posts = data.announcements || [];
  if (posts.length > 0) {
    const p = posts[0];
    return { title: p.title || "Message", body: p.body || "" };
  }
  if (ended && onHome) {
    return null;
  }
  if (ended && endedMsg) {
    return { title: "Auction finished", body: endedMsg };
  }
  if (ended) {
    return { title: "Auction finished", body: "See team standings below." };
  }
  return null;
}

function renderHomeOnlyBanner(data) {
  const el = document.getElementById("home-only-banner");
  if (!el) return;
  const st = data.settings?.auction_status;
  const welcome = (data.settings?.home_welcome_message || "").trim();
  const endedMsg = (data.settings?.auction_ended_message || "").trim();
  let html = "";
  if (st === "ended") {
    html = `<div class="home-completed-banner"><span class="completed-pill">Auction completed</span>${
      endedMsg ? `<p class="completed-msg">${esc(endedMsg)}</p>` : ""
    }</div>`;
  } else if (welcome) {
    html = `<div class="home-welcome-banner"><p>${esc(welcome)}</p></div>`;
  }
  patchHtml("home-only-banner", `${st}|${welcome}|${endedMsg}`, html);
}

function renderStatusRow(data) {
  const badge = document.getElementById("auction-status-badge");
  const aud = document.getElementById("audience-count");
  const st = data.settings?.auction_status || "setup";
  const paused = !!data.state?.paused && st === "live";
  if (badge) {
    badge.classList.remove("pill-live", "pill-paused", "pill-stopped", "pill-idle", "live-blink");
    if (st === "ended") {
      badge.textContent = "STOPPED";
      badge.classList.add("pill-stopped");
    } else if (st === "live") {
      if (paused) {
        badge.textContent = "PAUSED";
        badge.classList.add("pill-paused");
      } else {
        badge.textContent = "● LIVE";
        badge.classList.add("pill-live", "live-blink");
      }
    } else {
      badge.textContent = "WAITING";
      badge.classList.add("pill-idle");
    }
  }
  if (aud) {
    const n = Number(data.watching_count) || 0;
    aud.textContent = n === 1 ? "👁 1 watching" : `👁 ${n} watching`;
  }
}

function renderAnnouncements(data) {
  const el = document.getElementById("public-announcements");
  if (!el) return;
  const msg = latestOrganiserMessage(data);
  const st = data.settings?.auction_status;
  const sig = (msg ? msg.title + "|" + msg.body : "") + "|" + st;
  if (el.dataset.sig === sig) return;
  el.dataset.sig = sig;
  if (!msg) {
    el.innerHTML = "";
    el.classList.add("hidden");
    return;
  }
  el.classList.remove("hidden");
  const ended = st === "ended";
  const liveOn = st === "live";
  const cls = [
    "announce-card",
    ended ? "announce-ended" : "",
    liveOn ? "announce-live-big" : "",
  ]
    .filter(Boolean)
    .join(" ");
  el.innerHTML = `<article class="${cls}"><h3 class="announce-title">${esc(
    msg.title
  )}</h3><p class="announce-body">${esc(msg.body)}</p></article>`;
}

function syncHomeChrome(data) {
  const st = data.settings?.auction_status;
  const hero = document.querySelector(".hero-compact");
  if (hero) hero.classList.toggle("hero-minimal", st === "ended" || st === "live");
  const cd = document.getElementById("home-countdown");
  if (cd) cd.style.display = st === "setup" ? "" : "none";
}

function renderLot(data) {
  const st = data.state || {};
  const p = data.current_player;
  const status = data.settings?.auction_status;
  const live = status === "live";
  const ended = status === "ended";

  liveTimerSec = ended ? 0 : Number(data.timer_seconds) || 0;
  livePaused = ended ? false : !!st.paused;

  const panel = document.getElementById("lot-panel");
  if (!panel) return;

  let html;
  let sig;
  if (!live) {
    html = ended
      ? '<p class="lot-name">Bidding closed</p><p class="muted">Check organiser message and team standings below.</p>'
      : '<p class="lot-name">YPL Auction</p><p class="muted">Waiting for organiser to start…</p>';
    sig = "lot-" + (ended ? "end" : "wait");
  } else if (!p) {
    const pauseCls = livePaused ? "" : " live-blink";
    html = `<p class="live-now-pill${pauseCls}">${livePaused ? "PAUSED" : "● LIVE"}</p><p class="muted">Waiting for next player…</p>`;
    sig = "lot-between";
  } else {
    const cur = Number(st.current_bid) || 0;
    const opening = !data.high_team_name && cur === 0;
    const base = Number(p.base_price) || 0;
    const bid = opening ? base : cur || base;
    const bidText = opening
      ? `Base price ${fmt(base)} — captains may open at base`
      : `${fmt(bid)}${data.high_team_name ? " · " + data.high_team_name + " leads" : ""}`;
    const pausedHtml = livePaused ? '<p class="paused-banner">Timer paused</p>' : "";
    const liveCls = livePaused ? "" : " live-blink";
    html = `
    <p class="live-now-pill${liveCls}">${livePaused ? "PAUSED" : "● LIVE — BIDDING"}</p>
    ${pausedHtml}
    <p class="lot-name">${p.name}</p>
    <p class="bid-line">${bidText}</p>
    <p class="timer" id="live-timer">—</p>`;
    sig = `lot-${p.id}-${bid}-${opening}-${livePaused}`;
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
        .map((b) => teamBidRow(b.amount, b.team_id, b.team_name, esc, fmt))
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
      const cap = (t.captain_name || "").trim();
      const capLine = cap
        ? `<p class="team-captain-line"><span class="cap-badge">C</span> ${esc(cap)}</p>`
        : "";
      const squadLine =
        typeof squadBreakdownHtml === "function"
          ? squadBreakdownHtml(t, esc)
          : `<strong>${t.squad_count}</strong>/${t.squad_max}`;
      const mem = (t.members || [])
        .map((m) => {
          const ctag = m.is_captain ? " <span class='cap-badge'>C</span>" : "";
          const tag = m.is_icon ? " <span class='icon-tag icon-gold'>★</span>" : "";
          const price = m.is_icon ? "" : m.sold_price ? " " + fmt(m.sold_price) : "";
          return `<li>${esc(m.name)}${ctag}${tag}${price}</li>`;
        })
        .join("");
      const tc = t.team_id ? ` team-theme-${t.team_id}` : "";
      return `<div class="team-board-tile${tc}">
        <h4>${esc(t.display_name)}</h4>
        ${capLine}
        <p>${squadLine} · Spent ${fmt(t.spent)}</p>
        <p>Left ${fmt(t.purse_remaining)}</p>
        <ul class="team-board-roster team-board-roster-full">${mem || "<li class='muted'>No players yet</li>"}</ul>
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
  const bar = document.getElementById("auction-counts");
  if (!bar || !data.auction_ended) return;
  const c = data.counts || {};
  patchHtml(
    "auction-counts",
    "ended-" + JSON.stringify(c),
    `<span class="auction-status-pill ended">Auction complete</span>
    <span><strong>${c.sold || 0}</strong> sold</span>
    <span><strong>${c.unsold || 0}</strong> unsold</span>`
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
    renderStatusRow(data);
    renderHomeOnlyBanner(data);
    renderAnnouncements(data);
    syncHomeChrome(data);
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