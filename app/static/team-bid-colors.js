/** Team-colored bid chips (team-theme-1 … 4). */
function teamBidChip(teamId, teamName, esc) {
  const e = esc || ((s) => String(s ?? ""));
  const tid = parseInt(teamId, 10);
  const theme = tid >= 1 && tid <= 4 ? `team-theme-${tid}` : "team-theme-0";
  return `<span class="bh-team team-bid-chip ${theme}">${e(teamName || "—")}</span>`;
}

function teamBidRow(amount, teamId, teamName, esc, fmt) {
  const format = fmt || ((n) => "₹" + Number(n).toLocaleString("en-IN"));
  return `<li>${teamBidChip(teamId, teamName, esc)} <span class="bh-amt">${format(amount)}</span></li>`;
}