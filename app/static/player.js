function fmt(n) {
  return "₹" + Number(n).toLocaleString("en-IN");
}

let sig = {};

function renderTeams(data) {
  const grid = document.getElementById("player-teams-grid");
  if (!grid) return;
  const myTid = data.player?.team_id;
  const teams = data.teams || [];
  const key = JSON.stringify(teams) + "-" + myTid;
  if (sig.teams === key) return;
  sig.teams = key;
  grid.innerHTML = teams
    .map((t) => {
      const highlight = t.team_id === myTid ? " my-team-card" : "";
      const squadLine =
        typeof squadBreakdownHtml === "function"
          ? squadBreakdownHtml(t, (s) => s)
          : `${t.squad_count}/${t.squad_max}`;
      const mem = (t.members || [])
        .map((m) => {
          const ctag = m.is_captain ? " <span class='cap-badge'>C</span>" : "";
          const star = m.is_icon ? " ★" : "";
          const pr = m.is_icon ? "" : m.sold_price ? " " + fmt(m.sold_price) : "";
          return `<li>${m.name}${ctag}${star}${pr}</li>`;
        })
        .join("");
      return `<div class="team-board-tile team-theme-${t.team_id}${highlight}">
        <h4>${t.display_name}</h4>
        <p>${squadLine} · Spent ${fmt(t.spent)} · Left ${fmt(t.purse_remaining)}</p>
        <ul class="team-board-roster">${mem || '<li class="muted">—</li>'}</ul>
      </div>`;
    })
    .join("");
}

function renderBidHistory(data) {
  const ul = document.getElementById("player-bid-history");
  if (!ul) return;
  const hist = data.bid_history || [];
  const key = JSON.stringify(hist);
  if (sig.bids === key) return;
  sig.bids = key;
  if (!hist.length) {
    ul.innerHTML = '<li class="muted">No bids yet — history appears after you are auctioned.</li>';
    return;
  }
  ul.innerHTML = hist
    .map((b) => teamBidRow(b.amount, b.team_id, b.team_name, null, fmt))
    .join("");
}

function renderLive(data) {
  const el = document.getElementById("player-lot-text");
  const timerEl = document.getElementById("player-lot-timer");
  const teamLine = document.getElementById("player-team-line");
  const lot = document.getElementById("player-live-lot");
  if (!el) return;

  const p = data.player;
  if (data.my_team && teamLine) {
    teamLine.innerHTML = `Your team: <strong>${data.my_team.display_name}</strong>`;
  }

  const live = data.live || {};
  const st = live.state || {};
  const onBlock = live.current_player;
  const lotName = lot?.dataset?.playerName;

  if (live.auction_status === "ended") {
    el.textContent = "Auction finished — check squads below.";
    if (timerEl) timerEl.textContent = "";
    return;
  }
  if (live.auction_status !== "live") {
    el.textContent = "Auction not started yet.";
    if (timerEl) timerEl.textContent = "";
    return;
  }
  if (!onBlock) {
    el.textContent = "Between players…";
    if (timerEl) timerEl.textContent = "";
    return;
  }
  const bid = st.current_bid || onBlock.base_price;
  const you = onBlock.name === lotName;
  el.textContent =
    onBlock.name + (you ? " (you!)" : "") + " — " + fmt(bid) + (live.high_team_name ? " · " + live.high_team_name : "");
  if (timerEl) {
    timerEl.textContent = st.paused ? "Paused" : live.timer_seconds > 0 ? live.timer_seconds + "s" : "";
  }
}

async function poll() {
  try {
    const r = await fetch("/api/player/room", { credentials: "same-origin", cache: "no-store" });
    if (r.status === 401) {
      window.location.href = "/player/login";
      return;
    }
    const data = await r.json();
    renderLive(data);
    renderBidHistory(data);
    renderTeams(data);
  } catch (e) {}
}

setInterval(poll, 500);
poll();