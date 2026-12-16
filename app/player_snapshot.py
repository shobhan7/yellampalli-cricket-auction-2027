"""JSON for logged-in player dashboard."""

from app.db import get_conn, get_settings, row_to_dict
from app.live_snapshot import build_live_snapshot, _team_board


def build_player_snapshot(player_id: int) -> dict:
    with get_conn() as conn:
        player = row_to_dict(
            conn.execute("SELECT * FROM players WHERE id = ?", (player_id,)).fetchone()
        )
        if not player:
            return {"error": "not_found"}
        my_team = None
        if player.get("team_id"):
            my_team = row_to_dict(
                conn.execute("SELECT * FROM teams WHERE id = ?", (player["team_id"],)).fetchone()
            )
        settings = row_to_dict(get_settings(conn))
        teams = _team_board(conn, settings)
        bid_history = [
            row_to_dict(r)
            for r in conn.execute(
                """
                SELECT b.amount, b.created_at, t.display_name AS team_name, t.id AS team_id
                FROM bids b
                JOIN teams t ON t.id = b.team_id
                WHERE b.player_id = ?
                ORDER BY b.id ASC
                """,
                (player_id,),
            ).fetchall()
        ]
    live = build_live_snapshot(include_admin=False)
    return {
        "player": {
            "id": player["id"],
            "name": player["name"],
            "status": player["status"],
            "team_id": player.get("team_id"),
            "sold_price": player.get("sold_price"),
            "base_price": player.get("base_price"),
            "is_icon": int(player.get("is_icon_player") or 0),
        },
        "my_team": my_team,
        "teams": teams,
        "bid_history": bid_history,
        "live": {
            "auction_status": live.get("settings", {}).get("auction_status"),
            "current_player": live.get("current_player"),
            "state": live.get("state"),
            "high_team_name": live.get("high_team_name"),
            "timer_seconds": live.get("timer_seconds"),
            "recent_bids": (
                live.get("recent_bids") or []
                if (live.get("current_player") or {}).get("id") == player_id
                else []
            ),
        },
    }