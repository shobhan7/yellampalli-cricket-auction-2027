"""Keep team purse_remaining aligned with sold player prices."""

import sqlite3


def spent_on_sold_players(conn: sqlite3.Connection, team_id: int) -> int:
    row = conn.execute(
        """
        SELECT COALESCE(SUM(sold_price), 0) AS s FROM players
        WHERE team_id = ? AND status = 'sold' AND is_icon_player = 0
        """,
        (team_id,),
    ).fetchone()
    return int(row["s"])


def sync_team_purse(conn: sqlite3.Connection, team_id: int) -> None:
    team = conn.execute(
        "SELECT purse_total FROM teams WHERE id = ?", (team_id,)
    ).fetchone()
    if not team:
        return
    total = int(team["purse_total"])
    spent = spent_on_sold_players(conn, team_id)
    remaining = max(0, total - spent)
    conn.execute(
        "UPDATE teams SET purse_remaining = ? WHERE id = ?",
        (remaining, team_id),
    )


def sync_all_active_purses(conn: sqlite3.Connection) -> None:
    for row in conn.execute("SELECT id FROM teams WHERE is_active = 1"):
        sync_team_purse(conn, int(row["id"]))


def effective_purse_for_bid(conn, team_id: int, state) -> int:
    """Purse left for a new/high bid, accounting for this team's current leading bid on the block."""
    team = conn.execute(
        "SELECT purse_remaining FROM teams WHERE id = ?", (team_id,)
    ).fetchone()
    if not team:
        return 0
    purse = int(team["purse_remaining"])
    if not state or not state["current_player_id"]:
        return purse
    if int(state["high_team_id"] or 0) != team_id:
        return purse
    on_block = int(state["current_bid"] or 0)
    return purse + on_block