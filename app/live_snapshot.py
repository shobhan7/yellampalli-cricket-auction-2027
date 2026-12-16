"""Build JSON snapshots for live and captain polling."""

import json
from typing import Dict, List, Optional

from app.auction_logic import finalize_lot_if_expired
from app.auction_timer import timer_seconds
from app.db import get_conn, get_settings, max_bid_for_team, row_to_dict
from app.purse import effective_purse_for_bid

BID_STEPS = [(1000, "+1K"), (2000, "+2K"), (5000, "+5K"), (10000, "+10K"), (20000, "+20K")]


def _name_key(name: str) -> str:
    return " ".join((name or "").strip().lower().split())


def _bid_buttons(
    anchor: int, max_bid: int, *, base: int = 0, open_lot: bool = False
) -> List[dict]:
    """open_lot: no leader yet — allow opening bid at base price (no +1K minimum)."""
    buttons: List[dict] = []
    if open_lot and base > 0 and base <= max_bid:
        buttons.append(
            {
                "value": base,
                "label": "Base",
                "amount_label": f"₹{base:,} (base price)",
            }
        )
    for step, label in BID_STEPS:
        val = anchor + step
        if val <= max_bid and val not in [b["value"] for b in buttons]:
            buttons.append({"value": val, "label": label, "amount_label": f"₹{val:,}"})
    if not buttons and max_bid >= anchor + 1000:
        val = min(anchor + 1000, max_bid)
        buttons.append({"value": val, "label": "+1K", "amount_label": f"₹{val:,}"})
    elif not buttons and open_lot and base > 0 and base <= max_bid:
        buttons.append(
            {"value": base, "label": "Base", "amount_label": f"₹{base:,}"}
        )
    return buttons[:6]


def _parse_last_sale(state: Optional[dict]) -> Optional[dict]:
    if not state:
        return None
    raw = state.get("last_sale_json")
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None


def _auction_block(conn, state: dict) -> tuple:
    current_player = None
    recent_bids = []
    high_team_name = None
    if state and state.get("current_player_id"):
        pid = state["current_player_id"]
        current_player = row_to_dict(
            conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
        )
        recent_bids = [
            row_to_dict(r)
            for r in conn.execute(
                """
                SELECT b.amount, b.created_at, t.display_name AS team_name, t.id AS team_id
                FROM bids b JOIN teams t ON t.id = b.team_id
                WHERE b.player_id = ? ORDER BY b.id DESC LIMIT 20
                """,
                (pid,),
            ).fetchall()
        ]
    if state and state.get("high_team_id"):
        ht = conn.execute(
            "SELECT display_name FROM teams WHERE id = ?", (state["high_team_id"],)
        ).fetchone()
        high_team_name = ht["display_name"] if ht else None
    return current_player, recent_bids, high_team_name


def _player_counts(conn) -> dict:
    rows = conn.execute(
        """
        SELECT status, COUNT(*) AS c FROM players
        WHERE is_icon_player = 0 AND status NOT IN ('icon', 'captain')
        GROUP BY status
        """
    ).fetchall()
    by = {r["status"]: int(r["c"]) for r in rows}
    pool = by.get("pool", 0)
    unsold = by.get("unsold", 0)
    sold = by.get("sold", 0)
    live_n = by.get("live", 0)
    total = pool + unsold + sold + live_n
    return {
        "total": total,
        "pool": pool,
        "unsold": unsold,
        "sold": sold,
        "live": live_n,
        "remaining": pool + unsold + live_n,
    }


def _name_lists(conn) -> dict:
    up_next = [
        row_to_dict(r)
        for r in conn.execute(
            """
            SELECT id, name, status FROM players
            WHERE status = 'pool' AND is_icon_player = 0 ORDER BY batch_order, id LIMIT 80
            """
        ).fetchall()
    ]
    unsold = [
        row_to_dict(r)
        for r in conn.execute(
            """
            SELECT id, name FROM players
            WHERE status = 'unsold' AND is_icon_player = 0 ORDER BY id DESC LIMIT 80
            """
        ).fetchall()
    ]
    sold = [
        row_to_dict(r)
        for r in conn.execute(
            """
            SELECT p.name, p.sold_price, t.display_name AS team_name
            FROM players p
            LEFT JOIN teams t ON t.id = p.team_id
            WHERE p.status = 'sold' ORDER BY p.id DESC LIMIT 80
            """
        ).fetchall()
    ]
    return {"up_next": up_next, "unsold_list": unsold, "sold_list": sold}


def _team_board(conn, settings: dict) -> List[dict]:
    squad_max = int(settings.get("squad_max") or 16)
    board = []
    for t in conn.execute(
        "SELECT * FROM teams WHERE is_active = 1 ORDER BY id"
    ).fetchall():
        tid = t["id"]
        sold_n = conn.execute(
            "SELECT COUNT(*) AS c FROM players WHERE team_id = ? AND status = 'sold'",
            (tid,),
        ).fetchone()["c"]
        icon_n = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM players WHERE team_id = ? AND status = 'icon'",
                (tid,),
            ).fetchone()["c"]
        )
        captain_n = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM players WHERE team_id = ? AND status = 'captain'",
                (tid,),
            ).fetchone()["c"]
        )
        sold_n = int(sold_n)
        squad = icon_n + captain_n + sold_n
        spent = int(t["purse_total"]) - int(t["purse_remaining"])
        cap_key = _name_key(t["captain_name"] or "")
        captain_named = bool((t["captain_name"] or "").strip())
        members = []
        try:
            cap_pid = int(t["captain_player_id"] or 0)
        except (KeyError, TypeError, ValueError):
            cap_pid = 0
        for r in conn.execute(
            """
            SELECT id, name, sold_price, is_icon_player, status FROM players
            WHERE team_id = ? AND status IN ('sold', 'icon', 'captain')
            ORDER BY is_icon_player DESC, status = 'captain' DESC, sold_price DESC, name
            """,
            (tid,),
        ).fetchall():
            nm = r["name"]
            pid = int(r["id"])
            is_cap_status = r["status"] == "captain"
            members.append(
                {
                    "name": nm,
                    "sold_price": int(r["sold_price"] or 0),
                    "is_icon": int(r["is_icon_player"] or 0),
                    "is_captain": is_cap_status
                    or bool(
                        (cap_pid and pid == cap_pid)
                        or (cap_key and _name_key(nm) == cap_key)
                    ),
                }
            )
        captain_count = captain_n
        board.append(
            {
                "team_id": tid,
                "display_name": t["display_name"],
                "captain_name": (t["captain_name"] or "").strip(),
                "captain_named": captain_named,
                "captain_count": captain_count,
                "captain_on_roster": captain_count > 0,
                "sold_count": sold_n,
                "squad_count": squad,
                "icon_count": int(icon_n),
                "bought_count": int(sold_n),
                "squad_max": squad_max,
                "purse_remaining": int(t["purse_remaining"]),
                "spent": spent,
                "members": members,
            }
        )
    return board


def build_captain_snapshot(team_id: int) -> dict:
    with get_conn() as conn:
        finalize_lot_if_expired(conn)
        team = conn.execute("SELECT * FROM teams WHERE id = ?", (team_id,)).fetchone()
        if not team:
            return {"error": "team_not_found"}
        team_d = row_to_dict(team)
        settings = row_to_dict(get_settings(conn))
        state = row_to_dict(conn.execute("SELECT * FROM auction_state WHERE id = 1").fetchone())
        if state:
            state["current_bid"] = int(state.get("current_bid") or 0)
            state["paused"] = int(state.get("paused") or 0)

        players = [
            row_to_dict(r)
            for r in conn.execute(
                """
                SELECT id, name, status, is_icon_player, sold_price, base_price
                FROM players WHERE team_id = ? AND status IN ('icon', 'sold', 'captain')
                ORDER BY is_icon_player DESC, status = 'captain' DESC, sold_price DESC
                """,
                (team_id,),
            ).fetchall()
        ]
        from app.db import team_squad_count

        squad_count = team_squad_count(conn, team_id)
        squad_icon_count = sum(1 for p in players if p.get("status") == "icon")
        squad_bought_count = sum(1 for p in players if p.get("status") == "sold")
        squad_captain_count = sum(1 for p in players if p.get("status") == "captain")
        spent = int(team_d["purse_total"]) - int(team_d["purse_remaining"])
        current_player, recent_bids, high_team_name = _auction_block(conn, state)
        eff_purse = effective_purse_for_bid(conn, team_id, state)
        max_bid = max_bid_for_team(conn, team_id, purse_override=eff_purse)
        cp = current_player
        bid_now = int(state.get("current_bid") or 0) if state else 0
        base = int(cp["base_price"] or 0) if cp else 0
        anchor = bid_now if (state and state.get("high_team_id")) else base
        open_lot = bool(
            cp
            and bid_now == 0
            and not (state and state.get("high_team_id"))
        )

        from app.db import team_squad_count

        teams_summary = [
            {
                "id": t["id"],
                "display_name": t["display_name"],
                "purse_remaining": t["purse_remaining"],
                "squad_count": team_squad_count(conn, int(t["id"])),
            }
            for t in conn.execute(
                "SELECT id, display_name, purse_remaining FROM teams WHERE is_active = 1 ORDER BY id"
            ).fetchall()
        ]

        return {
            "team": team_d,
            "players": players,
            "squad_count": squad_count,
            "squad_max": int(settings.get("squad_max") or 16),
            "squad_icon_count": squad_icon_count,
            "squad_captain_count": squad_captain_count,
            "squad_bought_count": squad_bought_count,
            "max_bid": max_bid,
            "spent": spent,
            "settings": {
                "auction_status": settings.get("auction_status"),
                "min_bid_step": settings.get("min_bid_step"),
                "squad_max": settings.get("squad_max"),
                "reactions_enabled": int(settings.get("reactions_enabled") or 1),
                "event_year": int(settings.get("event_year") or 2027),
                "auction_ended_message": settings.get("auction_ended_message") or "",
            },
            "state": state,
            "timer_seconds": timer_seconds(state),
            "current_player": current_player,
            "high_team_name": high_team_name,
            "recent_bids": recent_bids,
            "you_are_high": bool(
                state and state.get("high_team_id") == team_id and current_player
            ),
            "bid_buttons": _bid_buttons(anchor, max_bid, base=base, open_lot=open_lot),
            "counts": _player_counts(conn),
            "last_sale": _parse_last_sale(state),
            "teams_summary": teams_summary,
            "team_board": _team_board(conn, settings),
            "lists": _name_lists(conn),
        }


def build_live_compact() -> dict:
    with get_conn() as conn:
        finalize_lot_if_expired(conn)
        settings = row_to_dict(get_settings(conn))
        state = row_to_dict(conn.execute("SELECT * FROM auction_state WHERE id = 1").fetchone())
        if state:
            state["current_bid"] = int(state.get("current_bid") or 0)
            state["paused"] = int(state.get("paused") or 0)
        current_player, _, high_team_name = _auction_block(conn, state)
        cp = current_player
        bid = int(state.get("current_bid") or 0) if state and cp else 0
        if cp and not bid:
            bid = int(cp.get("base_price") or 0)
        ended = settings.get("auction_status") == "ended"
        return {
            "auction_status": settings.get("auction_status"),
            "player_name": cp.get("name") if cp and not ended else None,
            "current_bid": bid if not ended else 0,
            "high_team_name": high_team_name if not ended else None,
            "timer_seconds": 0 if ended else timer_seconds(state),
            "paused": False if ended else bool(state and state.get("paused")),
            "event_year": int(settings.get("event_year") or 2027),
        }


def build_live_snapshot(include_admin: bool = False) -> dict:
    with get_conn() as conn:
        finalize_lot_if_expired(conn)
        settings = row_to_dict(get_settings(conn))
        state = row_to_dict(conn.execute("SELECT * FROM auction_state WHERE id = 1").fetchone())
        if state:
            state["current_bid"] = int(state.get("current_bid") or 0)
            state["paused"] = int(state.get("paused") or 0)

        settings["reactions_enabled"] = int(settings.get("reactions_enabled") or 1)
        settings["event_year"] = int(settings.get("event_year") or 2027)
        teams = [
            row_to_dict(r)
            for r in conn.execute(
                "SELECT * FROM teams WHERE is_active = 1 ORDER BY id"
            ).fetchall()
        ]
        current_player, recent_bids, high_team_name = _auction_block(conn, state)
        lists = _name_lists(conn) if include_admin else {
            "up_next": [],
            "unsold_list": [],
            "sold_list": [],
        }
        counts = _player_counts(conn)
        team_board = _team_board(conn, settings)

        all_roster = [
            row_to_dict(r)
            for r in conn.execute(
                """
                SELECT team_id, id, name, status, is_icon_player, sold_price, base_price
                FROM players WHERE status IN ('icon', 'sold', 'captain') AND team_id IS NOT NULL
                ORDER BY team_id, is_icon_player DESC, status = 'captain' DESC, sold_price DESC
                """
            ).fetchall()
        ]
        by_team: dict[int, list] = {t["id"]: [] for t in teams}
        for row in all_roster:
            by_team.setdefault(row["team_id"], []).append(row)

        ended = settings.get("auction_status") == "ended"
        squads = []
        total_spent = 0
        for t in teams:
            squad_players = by_team.get(t["id"], [])
            spent = t["purse_total"] - t["purse_remaining"]
            total_spent += spent
            squads.append(
                {
                    "team": t,
                    "players": squad_players if ended else [],
                    "squad_count": len(squad_players),
                    "max_bid": max_bid_for_team(conn, t["id"]),
                }
            )

        reaction_counts = {
            r["emoji_key"]: r["cnt"]
            for r in conn.execute(
                "SELECT emoji_key, COUNT(*) AS cnt FROM live_reactions GROUP BY emoji_key"
            ).fetchall()
        }

        announcements = [
            row_to_dict(r)
            for r in conn.execute(
                """
                SELECT * FROM announcements
                WHERE pinned = 1 OR show_on_live = 1
                ORDER BY pinned DESC, id DESC LIMIT 12
                """
            ).fetchall()
        ]

        recent_reactions = [
            row_to_dict(r)
            for r in conn.execute(
                "SELECT id, emoji_key, created_at FROM live_reactions ORDER BY id DESC LIMIT 12"
            ).fetchall()
        ][::-1]

        sold_bid_history = []
        last_sale = _parse_last_sale(state)
        if last_sale and last_sale.get("result") == "sold" and not current_player:
            pid_row = conn.execute(
                "SELECT id FROM players WHERE name = ? AND status = 'sold' ORDER BY id DESC LIMIT 1",
                (last_sale.get("player_name"),),
            ).fetchone()
            if pid_row:
                sold_bid_history = [
                    row_to_dict(r)
                    for r in conn.execute(
                        """
                        SELECT b.amount, t.display_name AS team_name, t.id AS team_id
                        FROM bids b JOIN teams t ON t.id = b.team_id
                        WHERE b.player_id = ? ORDER BY b.id ASC
                        """,
                        (pid_row["id"],),
                    ).fetchall()
                ]

        return {
            "settings": settings,
            "state": state,
            "timer_seconds": timer_seconds(state) if not ended else 0,
            "team_board": team_board,
            "auction_ended": ended,
            "current_player": current_player,
            "high_team_name": high_team_name,
            "teams": teams,
            "squads": squads,
            "total_spent": total_spent,
            "counts": counts,
            "last_sale": last_sale,
            "sold_bid_history": sold_bid_history,
            **lists,
            "reactions": reaction_counts,
            "announcements": announcements,
            "recent_bids": recent_bids,
            "recent_reactions": recent_reactions,
            "pool_left": counts["pool"] if include_admin else None,
        }