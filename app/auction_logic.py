import json
from datetime import datetime, timezone, timedelta
from typing import Optional, Tuple

from app.db import get_conn, get_settings, lot_seconds, max_bid_for_team, team_squad_count
from app.purse import effective_purse_for_bid, sync_team_purse


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def validate_bid(team_id: int, amount: int, player_id: int) -> Tuple[bool, str]:
    with get_conn() as conn:
        state = conn.execute("SELECT * FROM auction_state WHERE id = 1").fetchone()
        settings = get_settings(conn)
        if int(state["paused"]):
            return False, "Auction is paused"
        if state["current_player_id"] != player_id:
            return False, "This player is not on the block"
        player = conn.execute("SELECT * FROM players WHERE id = ?", (player_id,)).fetchone()
        if not player or player["status"] != "live":
            return False, "Invalid lot"
        squad_max = int(settings["squad_max"])
        if team_squad_count(conn, team_id) >= squad_max:
            return False, "Squad is full"
        min_step = int(settings["min_bid_step"])
        base = int(player["base_price"])
        current = int(state["current_bid"])
        high_team = state["high_team_id"]
        opening = current == 0 and high_team is None
        minimum = base if opening else current + min_step
        if amount < minimum:
            return False, f"Bid must be at least ₹{minimum:,}"
        if opening and amount == base:
            pass
        elif amount % min_step != 0:
            return False, f"Bid must be in ₹{min_step:,} steps"
        eff = effective_purse_for_bid(conn, team_id, state)
        if amount > eff:
            return False, "Insufficient purse"
        cap = max_bid_for_team(conn, team_id, purse_override=eff)
        if amount > cap:
            return False, f"Max allowed bid (squad reserve): ₹{cap:,}"
        return True, "OK"


def place_bid(team_id: int, amount: int, player_id: int) -> Tuple[bool, str]:
    ok, msg = validate_bid(team_id, amount, player_id)
    if not ok:
        return False, msg
    with get_conn() as conn:
        secs = lot_seconds(conn)
        conn.execute(
            """
            UPDATE auction_state SET current_bid = ?, high_team_id = ?,
                lot_ends_at = ?, paused_remaining_ms = NULL
            WHERE id = 1
            """,
            (amount, team_id, (_utcnow() + timedelta(seconds=secs)).isoformat()),
        )
        conn.execute(
            "INSERT INTO bids (player_id, team_id, amount, created_at) VALUES (?, ?, ?, ?)",
            (player_id, team_id, amount, _utcnow().isoformat()),
        )
    return True, "Bid placed"


def put_player_live(player_id: int) -> Tuple[bool, str]:
    with get_conn() as conn:
        settings = get_settings(conn)
        if settings["auction_status"] not in ("live", "setup"):
            pass
        prev = conn.execute("SELECT current_player_id FROM auction_state WHERE id = 1").fetchone()
        if prev["current_player_id"]:
            _sell_current(conn)
        player = conn.execute("SELECT * FROM players WHERE id = ?", (player_id,)).fetchone()
        if not player:
            return False, "Player not found"
        if player["is_icon_player"] or player["status"] in ("icon", "captain"):
            return False, "Icon and captain players are not auctioned"
        if player["status"] not in ("pool", "unsold"):
            return False, "Player not in pool"
        conn.execute(
            "UPDATE players SET status = 'live' WHERE id = ?", (player_id,)
        )
        secs = lot_seconds(conn)
        conn.execute(
            """
            UPDATE auction_state SET current_player_id = ?, current_bid = 0,
                high_team_id = NULL, lot_ends_at = ?, paused = 0,
                paused_remaining_ms = NULL
            WHERE id = 1
            """,
            (player_id, (_utcnow() + timedelta(seconds=secs)).isoformat()),
        )
        conn.execute(
            "UPDATE event_settings SET auction_status = 'live', updated_at = ? WHERE id = 1",
            (_utcnow().isoformat(),),
        )
    return True, "On block"


def finalize_lot_if_expired(conn=None) -> Optional[str]:
    if conn is not None:
        state = conn.execute("SELECT * FROM auction_state WHERE id = 1").fetchone()
        if not state["current_player_id"] or int(state["paused"]):
            return None
        ends = state["lot_ends_at"]
        if not ends:
            return None
        if _utcnow() < datetime.fromisoformat(ends):
            return None
        return _sell_current(conn)
    with get_conn() as c:
        return finalize_lot_if_expired(c)


def _sell_current(conn) -> str:
    state = conn.execute("SELECT * FROM auction_state WHERE id = 1").fetchone()
    pid = state["current_player_id"]
    player = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    high_team = state["high_team_id"]
    amount = int(state["current_bid"])
    if high_team and amount >= int(player["base_price"]):
        team = conn.execute(
            "SELECT display_name FROM teams WHERE id = ?", (high_team,)
        ).fetchone()
        team_name = team["display_name"] if team else "Team"
        conn.execute(
            """
            UPDATE players SET status = 'sold', team_id = ?, sold_price = ?
            WHERE id = ?
            """,
            (high_team, amount, pid),
        )
        sync_team_purse(conn, int(high_team))
        sale = json.dumps(
            {
                "player_name": player["name"],
                "team_name": team_name,
                "amount": amount,
                "result": "sold",
            }
        )
        msg = "sold"
    else:
        sale = json.dumps(
            {
                "player_name": player["name"],
                "team_name": None,
                "amount": 0,
                "result": "unsold",
            }
        )
        conn.execute("UPDATE players SET status = 'unsold' WHERE id = ?", (pid,))
        msg = "unsold"
    conn.execute(
        """
        UPDATE auction_state SET current_player_id = NULL, current_bid = 0,
            high_team_id = NULL, lot_ends_at = NULL, paused = 0,
            paused_remaining_ms = NULL, last_sale_json = ?
        WHERE id = 1
        """,
        (sale,),
    )
    return msg


def sell_now() -> Tuple[bool, str]:
    with get_conn() as conn:
        state = conn.execute("SELECT current_player_id FROM auction_state WHERE id = 1").fetchone()
        if not state["current_player_id"]:
            return False, "No active lot"
        result = _sell_current(conn)
        return True, result


def set_pause(paused: bool) -> None:
    with get_conn() as conn:
        state = conn.execute("SELECT * FROM auction_state WHERE id = 1").fetchone()
        if paused and state["lot_ends_at"] and not int(state["paused"]):
            ends = datetime.fromisoformat(state["lot_ends_at"])
            remaining = max(0, int((ends - _utcnow()).total_seconds() * 1000))
            conn.execute(
                "UPDATE auction_state SET paused = 1, paused_remaining_ms = ? WHERE id = 1",
                (remaining,),
            )
        elif not paused and int(state["paused"]):
            rem = state["paused_remaining_ms"] or lot_seconds(conn) * 1000
            conn.execute(
                """
                UPDATE auction_state SET paused = 0,
                    lot_ends_at = ? WHERE id = 1
                """,
                ((_utcnow() + timedelta(milliseconds=rem)).isoformat(),),
            )


def start_auction() -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE event_settings SET auction_status = 'live', updated_at = ? WHERE id = 1",
            (_utcnow().isoformat(),),
        )


def call_next_in_pool() -> Tuple[bool, str]:
    """Close current lot (if any), put the next pool player on block, set auction live."""
    with get_conn() as conn:
        prev = conn.execute("SELECT current_player_id FROM auction_state WHERE id = 1").fetchone()
        if prev["current_player_id"]:
            _sell_current(conn)
        row = conn.execute(
            """
            SELECT id FROM players WHERE status = 'pool' AND is_icon_player = 0
            ORDER BY batch_order, id LIMIT 1
            """
        ).fetchone()
        if not row:
            conn.execute(
                "UPDATE event_settings SET auction_status = 'live', updated_at = ? WHERE id = 1",
                (_utcnow().isoformat(),),
            )
            return False, "No players left in pool"
    return put_player_live(int(row["id"]))


def reset_mock_auction() -> None:
    """After a mock run: clear bids, reset purses, auction players back to pool. Icons stay on teams."""
    with get_conn() as conn:
        s = get_settings(conn)
        purse = int(s["purse_per_team"])
        conn.execute("DELETE FROM bids")
        conn.execute(
            """
            UPDATE players SET status = 'pool', sold_price = NULL, team_id = NULL
            WHERE is_icon_player = 0 AND status IN ('sold', 'unsold', 'live')
            """
        )
        conn.execute(
            """
            UPDATE auction_state SET current_player_id = NULL, current_bid = 0,
                high_team_id = NULL, lot_ends_at = NULL, paused = 0,
                paused_remaining_ms = NULL, last_sale_json = NULL
            WHERE id = 1
            """
        )
        conn.execute(
            "UPDATE event_settings SET auction_status = 'setup', updated_at = ? WHERE id = 1",
            (_utcnow().isoformat(),),
        )
        for t in conn.execute("SELECT id FROM teams WHERE is_active = 1").fetchall():
            conn.execute(
                "UPDATE teams SET purse_total = ?, purse_remaining = ? WHERE id = ?",
                (purse, purse, t["id"]),
            )


def _close_active_lot_for_shutdown(conn) -> None:
    """Finish or drop the current block safely before ending bidding."""
    state = conn.execute("SELECT * FROM auction_state WHERE id = 1").fetchone()
    if not state or not state["current_player_id"]:
        return
    if int(state["paused"] or 0):
        conn.execute("UPDATE auction_state SET paused = 0 WHERE id = 1")
    _sell_current(conn)


def end_auction(*, archive: bool = True) -> int:
    """Stop bidding, clear the block, optionally snapshot season for history."""
    from app.archive import archive_season

    year = 0
    with get_conn() as conn:
        conn.execute(
            "UPDATE auction_state SET paused = 1 WHERE id = 1",
        )
        finalize_lot_if_expired(conn)
        _close_active_lot_for_shutdown(conn)
        if archive:
            year = archive_season(conn)
        else:
            settings = get_settings(conn)
            year = int(settings["event_year"] or 2027)
        conn.execute(
            """
            UPDATE auction_state SET current_player_id = NULL, current_bid = 0,
                high_team_id = NULL, lot_ends_at = NULL, paused = 0,
                paused_remaining_ms = NULL
            WHERE id = 1
            """
        )
        conn.execute(
            "UPDATE event_settings SET auction_status = 'ended', updated_at = ? WHERE id = 1",
            (_utcnow().isoformat(),),
        )
    return year


def freeze_and_close_season() -> int:
    """Archive full season (tracker history) and end bidding."""
    return end_auction(archive=True)