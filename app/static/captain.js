function fmt(n) {
  return "₹" + Number(n).toLocaleString("en-IN");
}

let capTimerSec = 0;
let capPaused = false;

function tickTimer() {
  const el = document.getElementById("cap-timer");
  if (!el) return;
  if (capPaused) {
    el.textContent = "PAUSED";
    return;
  }
  el.textContent = capTimerSec > 0 ? capTimerSec + "s" : "—";
}

function renderSquadList(data) {
  const ul = document.getElementById("cap-squad-list");
  if (!ul) return;
  const items = data.players || [];
  ul.innerHTML = items.length
    ? items
        .map((p) => {
          const isIcon = p.status === "icon" || p.is_icon_player;
          const isCap = p.status === "captain";
          const tags = isCap ? " <span class='cap-badge'>C</span>" : isIcon ? " ★" : "";
          const pr = isIcon || isCap ? "" : p.sold_price ? ` ${fmt(p.sold_price)}` : "";
          return `<li>${p.name}${tags}${pr}</li>`;
        })
        .join("")
    : '<li class="muted">No buys yet</li>';
}

function renderAuctionLists(data) {
  const lists = data.lists || {};
  const sold = document.getElementById("cap-sold-list");
  const up = document.getElementById("cap-upnext-list");
  const uns = document.getElementById("cap-unsold-list");
  if (sold) {
    const rows = lists.sold_list || [];
    sold.innerHTML = rows.length
      ? rows
          .map(
            (p) =>
              `<li><strong>${p.name}</strong> → ${p.team_name || "—"} <span class="amt">${fmt(p.sold_price || 0)}</span></li>`
          )
          .join("")
      : '<li class="muted">None sold yet</li>';
  }
  if (up) {
    const rows = lists.up_next || [];
    up.innerHTML = rows.length
      ? rows.map((p) => `<li>${p.name}</li>`).join("")
      : '<li class="muted">Pool empty</li>';
  }
  if (uns) {
    const rows = lists.unsold_list || [];
    uns.innerHTML = rows.length
      ? rows.map((p) => `<li>${p.name}</li>`).join("")
      : '<li class="muted">None</li>';
  }
}

let capSig = {};
function renderTeamBoard(data) {
  const el = document.getElementById("cap-team-board");
  if (!el) return;
  const board = data.team_board || [];
  const sig = JSON.stringify(board);
  if (capSig.board === sig) return;
  capSig.board = sig;
  el.innerHTML = board.length
    ? board
        .map((t) => {
          const cap = (t.captain_name || "").trim();
          const capLine = cap ? `<p class="team-captain-line"><span class="cap-badge">C</span> ${cap}</p>` : "";
          const squadLine =
            typeof squadBreakdownHtml === "function"
              ? squadBreakdownHtml(t, (s) => s)
              : `<strong>${t.squad_count}</strong>/${t.squad_max}`;
          const mem = (t.members || [])
            .map((m) => {
              const ctag = m.is_captain ? " <span class='cap-badge'>C</span>" : "";
              const tag = m.is_icon ? " <span class='icon-tag icon-gold'>★</span>" : "";
              const price = m.is_icon ? "" : m.sold_price ? ` ${fmt(m.sold_price)}` : "";
              return `<li>${m.name}${ctag}${tag}${price}</li>`;
            })
            .join("");
          const tc = t.team_id ? ` team-theme-${t.team_id}` : "";
          return `<div class="team-board-tile${tc}">
        <h4>${t.display_name}</h4>
        ${capLine}
        <p>${squadLine} · Spent ${fmt(t.spent)}</p>
        <p>Left ${fmt(t.purse_remaining)}</p>
        <ul class="team-board-roster team-board-roster-full">${mem || "<li class='muted'>No players yet</li>"}</ul>
      </div>`;
        })
        .join("")
    : '<p class="muted">No teams</p>';
}

function renderEnded(data) {
  const el = document.getElementById("cap-ended-banner");
  if (!el) return;
  if (data.settings?.auction_status !== "ended") {
    el.classList.add("hidden");
    return;
  }
  const msg = (data.settings?.auction_ended_message || "").trim();
  el.classList.remove("hidden");
  el.textContent = msg || "Auction ended — see home page for details.";
}

function renderSaleBanner(data) {
  const el = document.getElementById("cap-sale-banner");
  if (!el) return;
  const sale = data.last_sale;
  if (!sale || data.current_player) {
    el.classList.add("hidden");
    return;
  }
  el.classList.remove("hidden");
  if (sale.result === "sold") {
    el.innerHTML = `Sold: <strong>${sale.player_name}</strong> → ${sale.team_name} (${fmt(sale.amount)})`;
  } else {
    el.innerHTML = `Unsold: <strong>${sale.player_name}</strong>`;
  }
}

function renderBidPanel(data) {
  const panel = document.getElementById("cap-bid-panel");
  if (!panel) return;
  const cp = data.current_player;
  const st = data.state || {};
  capTimerSec = Number(data.timer_seconds) || 0;
  capPaused = !!st.paused;

  if (!cp || data.settings?.auction_status !== "live") {
    panel.innerHTML =
      '<p class="muted">No player on block — watch standings and lists below.</p>';
    return;
  }

  const high = data.you_are_high ? '<p class="high-badge">You lead</p>' : "";
  const pause = capPaused ? '<p class="paused-banner">Paused</p>' : "";
  const bidLine = fmt(st.current_bid || cp.base_price);
  const leader = data.high_team_name ? ` · ${data.high_team_name}` : "";

  const buttons = (data.bid_buttons || [])
    .map((b) => {
      const tip = b.amount_label || "";
      return `<button class="btn bid-chip bid-chip-amt" name="amount" value="${b.value}" type="submit" title="${tip}">${b.label}</button>`;
    })
    .join("");

  const bids = (data.recent_bids || [])
    .map((b) => teamBidRow(b.amount, b.team_id, b.team_name, null, fmt))
    .join("");

  panel.innerHTML = `
    <h2 class="bid-title" id="cap-lot-name">${cp.name}</h2>
    ${high}${pause}
    <p class="bid-now" id="cap-bid-line">Current ${bidLine}${leader}</p>
    <p class="timer" id="cap-timer">—</p>
  <form method="post" action="/captain/bid" class="cap-bid-form">
    <div class="bid-grid captain-bid-grid">${buttons || '<p class="muted">Cannot bid — check purse / squad limit</p>'}</div>
  </form>
  <ul class="bid-feed-list bid-feed-full" id="cap-bid-feed">${bids}</ul>`;
}

function updateStats(data) {
  const t = data.team;
  const set = (id, text) => {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
  };
  set("cap-purse", fmt(t.purse_remaining));
  set("cap-maxbid", fmt(data.max_bid));
  const ic = data.squad_icon_count ?? 0;
  const cc = data.squad_captain_count ?? 0;
  const bo = data.squad_bought_count ?? 0;
  set("cap-squad", `${data.squad_count}/${data.squad_max} · ★${ic} · C${cc} · ${bo} bought`);
  set("cap-spent", fmt(data.spent));
  if (data.counts) set("cap-total-players", String(data.counts.total));
}

async function pollRoom() {
  try {
    const r = await fetch("/api/captain/room", { credentials: "same-origin", cache: "no-store" });
    if (r.status === 401) {
      window.location.href = "/captain/login";
      return;
    }
    const data = await r.json();
    updateStats(data);
    renderSaleBanner(data);
    renderBidPanel(data);
    renderSquadList(data);
    renderTeamBoard(data);
    renderAuctionLists(data);
    renderEnded(data);
    tickTimer();
  } catch (e) {}
}

setInterval(tickTimer, 250);
setInterval(pollRoom, 500);
pollRoom();