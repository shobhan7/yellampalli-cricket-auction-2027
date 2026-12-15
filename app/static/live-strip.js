function fmt(n) {
  return "₹" + Number(n).toLocaleString("en-IN");
}

function setStatusPill(el, status, paused) {
  if (!el) return;
  el.classList.remove("pill-live", "pill-paused", "pill-stopped", "pill-idle", "live-blink");
  if (status === "ended") {
    el.textContent = "STOPPED";
    el.classList.add("pill-stopped");
    return;
  }
  if (status === "live") {
    if (paused) {
      el.textContent = "PAUSED";
      el.classList.add("pill-paused");
    } else {
      el.textContent = "LIVE";
      el.classList.add("pill-live", "live-blink");
    }
    return;
  }
  el.textContent = "WAITING";
  el.classList.add("pill-idle");
}

function setViewers(el, n) {
  if (!el) return;
  const num = Number(n) || 0;
  el.textContent = num === 1 ? "1 watching" : `${num} watching`;
}

async function pollLiveStrip() {
  const bar = document.getElementById("global-live-strip");
  if (!bar) return;
  const pill = document.getElementById("gls-status-pill");
  const nameEl = document.getElementById("gls-player");
  const bidEl = document.getElementById("gls-bid");
  const timerEl = document.getElementById("gls-timer");
  const viewersEl = document.getElementById("gls-viewers");
  try {
    const r = await fetch("/api/live/compact", { credentials: "same-origin", cache: "no-store" });
    const d = await r.json();
    const st = d.auction_status;
    const live = st === "live";
    setStatusPill(pill, st, d.paused);
    setViewers(viewersEl, d.watching_count);

    bar.classList.toggle("gls-active", live && !d.paused);
    bar.classList.toggle("gls-ended", st === "ended");
    bar.classList.toggle("gls-paused", live && d.paused);

    if (st === "ended") {
      if (nameEl) nameEl.textContent = "Auction stopped";
      if (bidEl) bidEl.textContent = "";
      if (timerEl) timerEl.textContent = "";
      return;
    }
    if (!live || !d.player_name) {
      if (nameEl) nameEl.textContent = live ? "Between players" : "Not started";
      if (bidEl) bidEl.textContent = live ? "Next player soon" : "";
      if (timerEl) timerEl.textContent = live && d.paused ? "PAUSED" : "";
      return;
    }
    if (nameEl) nameEl.textContent = d.player_name;
    if (bidEl) {
      bidEl.textContent =
        fmt(d.current_bid) + (d.high_team_name ? " · " + d.high_team_name : "");
    }
    if (timerEl) {
      if (d.paused) timerEl.textContent = "PAUSED";
      else timerEl.textContent = d.timer_seconds > 0 ? d.timer_seconds + "s" : "";
    }
  } catch (e) {}
}

setInterval(pollLiveStrip, 500);
pollLiveStrip();