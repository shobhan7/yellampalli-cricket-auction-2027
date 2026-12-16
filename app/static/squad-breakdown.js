/** Shared squad line: icon + captain + bought (captain counts as a player in squad). */
function squadBreakdownHtml(t, esc) {
  const e = esc || ((s) => String(s ?? ""));
  const ic = t.icon_count != null ? t.icon_count : 0;
  const cap = t.captain_count != null ? t.captain_count : 0;
  const bo = t.bought_count != null ? t.bought_count : t.sold_count || 0;
  const max = t.squad_max || "—";
  let line = `<strong>${t.squad_count}</strong>/${max} · ★${ic} icon · <span class="cap-badge">C</span>${cap} captain · ${bo} bought`;
  if (ic + cap === 2 && bo === 0) {
    line += ` <span class="muted">(reserved — not in auction)</span>`;
  }
  return line;
}