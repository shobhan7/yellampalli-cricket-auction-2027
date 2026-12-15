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
      el.textContent = "Auction window open";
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

initCountdown();