(function () {
  const fmtCr = (n) => {
    const x = Number(n) || 0;
    if (x >= 100000) return "₹" + (x / 100000).toFixed(2).replace(/\.?0+$/, "") + " Cr";
    if (x >= 1000) return "₹" + (x / 1000).toFixed(0) + " L";
    return "₹" + x.toLocaleString("en-IN");
  };
  const fmt = (n) => "₹" + (Number(n) || 0).toLocaleString("en-IN");
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  let year = window.__TRACKER_YEAR__ || 2027;
  let data = window.__TRACKER_INIT__ || {};
  let searchQ = "";

  const yearSel = document.getElementById("tracker-year-select");
  yearSel?.addEventListener("change", () => {
    window.location.href = "/tracker/" + yearSel.value;
  });

  const searchEl = document.getElementById("tracker-search");
  searchEl?.addEventListener("input", () => {
    searchQ = searchEl.value.trim().toLowerCase();
    render();
  });

  document.querySelectorAll(".cbz-tab").forEach((btn) => {
    btn.addEventListener("click", () => goTab(btn.dataset.tab));
  });
  document.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.addEventListener("click", () => goTab(btn.dataset.goto));
  });

  function goTab(tab) {
    document.querySelectorAll(".cbz-tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === tab);
    });
    document.querySelectorAll(".cbz-panel").forEach((p) => {
      const on = p.id === "tab-" + tab;
      p.classList.toggle("active", on);
      p.hidden = !on;
    });
  }

  const drawer = document.getElementById("tracker-bid-drawer");
  const bidList = document.getElementById("tracker-bid-list");
  document.getElementById("tracker-bid-close")?.addEventListener("click", () => drawer?.classList.add("hidden"));
  drawer?.addEventListener("click", (e) => {
    if (e.target === drawer) drawer.classList.add("hidden");
  });

  function openBids(playerId, playerName) {
    if (!drawer || !bidList) return;
    const rows = (data.bids_by_player && data.bids_by_player[String(playerId)]) || [];
    document.getElementById("bid-drawer-title").textContent = playerName;
    bidList.innerHTML = rows.length
      ? rows
          .map(
            (b, i) =>
              `<li><span class="cbz-bid-step">${i + 1}</span>
              ${teamBidChip(b.team_id, b.team_name, esc)}
              <span class="bh-amt">${fmt(b.amount)}</span>
              <span class="muted small">${esc(b.created_at || "")}</span></li>`
          )
          .join("")
      : '<li class="muted">No bids recorded for this player</li>';
    drawer.classList.remove("hidden");
  }

  function matchesSearch(name) {
    if (!searchQ) return true;
    return String(name || "").toLowerCase().includes(searchQ);
  }

  function playerCard(p, status) {
    const st = status || "SOLD";
    const badge = st === "UNSOLD" ? "cbz-badge-unsold" : "cbz-badge-sold";
    const team = p.team_name
      ? `<span class="cbz-team-chip team-theme-${p.team_id || 0}">${esc(p.team_name)}</span>`
      : "";
    return `<article class="cbz-pcard" data-name="${esc(p.name)}">
      <div class="cbz-pcard-head">
        <strong>${esc(p.name)}</strong>
        <span class="cbz-badge ${badge}">${st}</span>
      </div>
      ${p.role ? `<p class="muted small">${esc(p.role)}</p>` : ""}
      <div class="cbz-pcard-row">
        <span>Base ${fmt(p.base_price)}</span>
        <span class="cbz-final">${st === "SOLD" ? fmt(p.sold_price) : "—"}</span>
      </div>
      ${team}
      ${st === "SOLD" && p.id ? `<button type="button" class="linkish cbz-history-btn" data-pid="${p.id}" data-pname="${esc(p.name)}">Bid history</button>` : ""}
    </article>`;
  }

  function bindHistoryButtons(root) {
    root?.querySelectorAll(".cbz-history-btn").forEach((btn) => {
      btn.addEventListener("click", () => openBids(btn.dataset.pid, btn.getAttribute("data-pname") || ""));
    });
  }

  function render() {
    const live = data.live && data.auction_status === "live";
    const ended = data.auction_status === "ended";
    const st = document.getElementById("tracker-live-status");
    if (st) {
      st.innerHTML = `
        <span class="cbz-live-pill ${live ? "pill-live" : ended ? "pill-ended" : ""}">${live ? "LIVE" : ended ? "ENDED" : (data.auction_status || "").toUpperCase()}</span>
        <h2>${esc(data.headline || "YPL " + year)}</h2>
        <p class="muted">${esc(data.subtitle || "")}</p>
        `;
    }

    const sold = (data.sold || []).filter((p) => matchesSearch(p.name));
    const recent = (data.recent_completed || data.sold || []).slice(0, 12);

    const feed = document.getElementById("tracker-live-feed");
    if (feed) {
      feed.innerHTML = sold.length
        ? sold
            .slice(0, 20)
            .map((p) => playerCard(p, "SOLD"))
            .join("")
        : '<p class="muted">No sold players yet.</p>';
      bindHistoryButtons(feed);
    }

    const recentEl = document.getElementById("tracker-recent");
    if (recentEl) {
      recentEl.innerHTML = recent.length
        ? recent.map((p) => playerCard(p, "SOLD")).join("")
        : '<p class="muted small">Nothing completed yet.</p>';
      bindHistoryButtons(recentEl);
    }

    const asideUn = document.getElementById("tracker-aside-unsold");
    if (asideUn) {
      const u = (data.unsold || []).slice(0, 8);
      asideUn.innerHTML = u.length
        ? u.map((p) => `<li>${esc(p.name)} <span class="muted">${fmt(p.base_price)}</span></li>`).join("")
        : "<li class='muted'>—</li>";
    }

    const soldBody = document.querySelector("#tracker-sold-table tbody");
    if (soldBody) {
      soldBody.innerHTML = sold
        .map(
          (p) => `<tr>
          <td>${esc(p.name)}</td>
          <td>${esc(p.role || "—")}</td>
          <td>${fmt(p.base_price)}</td>
          <td><strong>${fmt(p.sold_price)}</strong></td>
          <td>${p.team_name ? teamBidChip(p.team_id, p.team_name, esc) : "—"}</td>
          <td><button type="button" class="linkish cbz-history-btn" data-pid="${p.id}" data-pname="${esc(p.name)}">View</button></td>
        </tr>`
        )
        .join("");
      bindHistoryButtons(soldBody);
    }

    const unsold = document.getElementById("tracker-unsold-list");
    if (unsold) {
      const list = (data.unsold || []).filter((p) => matchesSearch(p.name));
      unsold.innerHTML = list.length
        ? list.map((p) => `<li>${esc(p.name)} <span class="muted">${fmt(p.base_price)} base</span></li>`).join("")
        : '<li class="muted">No unsold players</li>';
    }

    const teamsBody = document.getElementById("tracker-teams-tbody");
    if (teamsBody) {
      teamsBody.innerHTML = (data.teams || [])
        .map((t, i) => {
          const tid = t.id || i + 1;
          const spent = t.spent != null ? t.spent : Number(t.purse_total) - Number(t.purse_remaining);
          const members = (t.members || [])
            .map((m) => {
              const badges =
                (m.is_captain ? ' <span class="cap-badge">C</span>' : "") +
                (m.is_icon ? ' <span class="icon-tag icon-gold">★</span>' : "");
              const pr = m.is_icon ? " Icon" : m.sold_price ? ` ${fmt(m.sold_price)}` : "";
              return `<li>${esc(m.name)}${badges}${pr}</li>`;
            })
            .join("");
          const playersCol =
            typeof squadBreakdownHtml === "function"
              ? squadBreakdownHtml(t, esc)
              : `${t.squad_count}/${t.squad_max || 16}`;
          return `<tr class="cbz-team-row team-theme-${tid}">
            <td><button type="button" class="cbz-expand" aria-expanded="false" data-team="${tid}">›</button></td>
            <td><strong>${esc(t.display_name)}</strong></td>
            <td>${fmtCr(spent)}</td>
            <td>${fmtCr(t.purse_remaining)}</td>
            <td>${playersCol}</td>
          </tr>
          <tr class="cbz-team-detail hidden" data-detail="${tid}">
            <td colspan="5">
              <ul class="team-board-roster">${members || "<li class='muted'>No players</li>"}</ul>
            </td>
          </tr>`;
        })
        .join("");

      teamsBody.querySelectorAll(".cbz-expand").forEach((btn) => {
        btn.addEventListener("click", () => {
          const id = btn.dataset.team;
          const row = teamsBody.querySelector(`tr[data-detail="${id}"]`);
          if (!row) return;
          row.classList.toggle("hidden");
          const open = !row.classList.contains("hidden");
          btn.setAttribute("aria-expanded", open ? "true" : "false");
          btn.textContent = open ? "∨" : "›";
        });
      });
    }

    const champs = document.getElementById("tracker-champions");
    if (champs) {
      const rows = data.season_champions || [];
      champs.innerHTML = rows.length
        ? rows
            .map((s) => {
              const w = (s.winner_name || "").trim();
              const r = (s.runner_up_name || "").trim();
              const n = (s.season_notes || "").trim();
              return `<article class="champion-card">
                <h3 class="champion-year">${s.year}</h3>
                ${w ? `<p class="champion-winner"><span class="trophy">🏆</span> <strong>${esc(w)}</strong> <span class="muted">Winner</span></p>` : ""}
                ${r ? `<p class="champion-runner"><span class="medal">🥈</span> <strong>${esc(r)}</strong> <span class="muted">Runner-up</span></p>` : ""}
                ${!w && !r ? "<p class='muted'>Results not posted yet.</p>" : ""}
                ${n ? `<p class="champion-notes">${esc(n)}</p>` : ""}
                <a href="/tracker/${s.year}" class="linkish">Auction ${s.year} →</a>
              </article>`;
            })
            .join("")
        : "<p class='muted'>No seasons listed yet.</p>";
    }

    const info = document.getElementById("tracker-info-card");
    if (info) {
      const body = (data.tracker_info || "").trim();
      const sched = data.auction_scheduled_at
        ? `<p><strong>Scheduled</strong> ${esc(data.auction_scheduled_at)}</p>`
        : "";
      info.innerHTML = `
        <p><strong>Season</strong> ${year} · <strong>Status</strong> ${esc(data.auction_status)}</p>
        ${sched}
        <div class="tracker-info-body">${body ? esc(body).replace(/\n/g, "<br>") : "<p class='muted'>Organiser has not posted info yet.</p>"}</div>`;
    }
  }

  render();

  async function poll() {
    if (!data.live) return;
    try {
      const r = await fetch("/api/tracker/" + year, { cache: "no-store" });
      if (r.ok) {
        data = await r.json();
        render();
      }
    } catch (_) {}
    setTimeout(poll, 4000);
  }
  poll();
})();