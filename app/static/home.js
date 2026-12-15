function fmt(n) {
  return "₹" + Number(n).toLocaleString("en-IN");
}

let homeTimer = 0;
let homePaused = false;

function tickHomeTimer() {
  const el = document.getElementById("home-live-timer");
  if (!el) return;
  el.textContent = homePaused ? "PAUSED" : homeTimer > 0 ? homeTimer + "s" : "—";
  el.classList.toggle("paused-frozen", homePaused);
}

function headlineFrom(data) {
  const s = data.settings || {};
  const h = (s.live_headline || "").trim();
  if (h) return h;
  return `YPL Auction ${s.event_year || 2027}`;
}

function renderHomeEnded(data) {
  const block = document.getElementById("home-ended-block");
  const text = document.getElementById("home-ended-text");
  if (!block) return;
  if (data.settings?.auction_status !== "ended") {
    block.classList.add("hidden");
    return;
  }
  block.classList.remove("hidden");
  const msg = (data.settings?.auction_ended_message || "").trim();
  if (text) {
    text.className = msg ? "ended-rich" : "muted";
    text.textContent = msg || "Auction finished — organiser can add a thank-you message in admin.";
  }
}

async function pollHomeLive() {
  const playerEl = document.getElementById("home-live-player");
  const bidEl = document.getElementById("home-live-bid");
  const board = document.getElementById("home-live-board");
  if (!playerEl) return;
  try {
    const r = await fetch("/api/live", { credentials: "same-origin", cache: "no-store" });
    const data = await r.json();
    const st = data.state || {};
    const status = data.settings?.auction_status;
    const live = status === "live";
    const ended = status === "ended";
    const p = data.current_player;

    renderHomeEnded(data);

    homeTimer = Number(data.timer_seconds) || 0;
    homePaused = !!st.paused;
    tickHomeTimer();

    if (ended) {
      playerEl.textContent = headlineFrom(data);
      if (bidEl) bidEl.textContent = "Auction complete — see message below";
      board?.classList.remove("home-live-active");
      return;
    }

    if (!live) {
      playerEl.textContent = headlineFrom(data);
      if (bidEl) bidEl.textContent = "Waiting for organiser to start the auction";
      board?.classList.remove("home-live-active");
      return;
    }
    board?.classList.add("home-live-active");
    if (!p) {
      playerEl.textContent = "Between players";
      if (bidEl) bidEl.textContent = data.last_sale
        ? `Last: ${data.last_sale.player_name} → ${data.last_sale.team_name || "unsold"}`
        : "Next player coming up…";
      return;
    }
    const bid = st.current_bid || p.base_price;
    playerEl.textContent = p.name;
    if (bidEl) {
      bidEl.textContent =
        fmt(bid) + (data.high_team_name ? " · " + data.high_team_name + " leads" : " · open bidding");
    }
  } catch (e) {}
}

function initCountdown() {
  const el = document.getElementById("home-countdown");
  if (!el) return;
  const raw = (el.dataset.scheduled || "").trim();
  if (!raw) {
    el.style.display = "none";
    return;
  }
  el.style.display = "block";
  const target = new Date(raw.replace(" ", "T"));
  function tick() {
    const diff = target - Date.now();
    if (diff <= 0) {
      el.textContent = "Auction window open — join live hall";
      return;
    }
    const h = Math.floor(diff / 3600000);
    const m = Math.floor((diff % 3600000) / 60000);
    const s = Math.floor((diff % 60000) / 1000);
    el.textContent = `Starts in ${h}h ${m}m ${s}s`;
  }
  tick();
  setInterval(tick, 1000);
}

setInterval(tickHomeTimer, 250);
setInterval(pollHomeLive, 500);
pollHomeLive();
initCountdown();