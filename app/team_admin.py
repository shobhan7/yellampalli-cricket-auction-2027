"""Admin team updates (icon, captain, name)."""

import sqlite3
from typing import Optional

from app.purse import sync_team_purse


def apply_icon_player(conn: sqlite3.Connection, tid: int, pid: int) -> None:
    p = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    if not p or p["is_icon_player"]:
        raise ValueError("Bad player for icon")
    st = p["status"]
    if st in ("pool", "unsold"):
        pass
    elif st == "sold" and int(p["team_id"] or 0) == tid:
        pass
    else:
        raise ValueError("Icon must be pool/unsold or sold on this team")
    conn.execute(
        "UPDATE players SET is_icon_player = 0, status = 'pool', team_id = NULL, sold_price = NULL "
        "WHERE is_icon_player = 1 AND team_id = ?",
        (tid,),
    )
    conn.execute(
        """
        UPDATE players SET is_icon_player = 1, status = 'icon', team_id = ?,
            sold_price = NULL, batch_id = NULL
        WHERE id = ?
        """,
        (tid, pid),
    )
    sync_team_purse(conn, tid)


def release_team_captains(conn: sqlite3.Connection, tid: int) -> None:
    conn.execute(
        """
        UPDATE players SET status = 'pool', team_id = NULL, sold_price = NULL
        WHERE team_id = ? AND status = 'captain'
        """,
        (tid,),
    )


def apply_captain_player(conn: sqlite3.Connection, tid: int, pid: int) -> None:
    p = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
    if not p:
        raise ValueError("Invalid captain player")
    if int(p["is_icon_player"] or 0) == 1:
        raise ValueError("Pick a non-icon player as captain (icon is separate)")
    if p["status"] == "icon":
        raise ValueError("Icon player cannot be captain slot")
    if p["status"] == "sold" and int(p["team_id"] or 0) not in (0, tid):
        raise ValueError("Player already sold to another team")
    release_team_captains(conn, tid)
    if p["status"] == "sold" and int(p["team_id"] or 0) == tid:
        return
    if p["status"] not in ("pool", "unsold", "captain"):
        raise ValueError("Captain must be from pool or unsold")
    conn.execute(
        """
        UPDATE players SET status = 'captain', team_id = ?, sold_price = NULL, batch_id = NULL
        WHERE id = ?
        """,
        (tid, pid),
    )


def save_team_bundle(
    conn: sqlite3.Connection,
    tid: int,
    *,
    display_name: str,
    captain_player_id: Optional[int] = None,
    clear_captain: bool = False,
    icon_player_id: Optional[int] = None,
    captain_pin: Optional[str] = None,
) -> None:
    name = display_name.strip()[:80]
    if not name:
        raise ValueError("Team name required")
    conn.execute("UPDATE teams SET display_name = ? WHERE id = ?", (name, tid))
    if captain_pin is not None:
        conn.execute(
            "UPDATE teams SET captain_pin = ? WHERE id = ?",
            (captain_pin.strip(), tid),
        )
    if clear_captain:
        release_team_captains(conn, tid)
        conn.execute(
            "UPDATE teams SET captain_name = NULL, captain_player_id = NULL WHERE id = ?",
            (tid,),
        )
    elif captain_player_id is not None:
        apply_captain_player(conn, tid, int(captain_player_id))
        prow = conn.execute("SELECT id, name FROM players WHERE id = ?", (captain_player_id,)).fetchone()
        if not prow:
            raise ValueError("Invalid captain player")
        conn.execute(
            "UPDATE teams SET captain_name = ?, captain_player_id = ? WHERE id = ?",
            (prow["name"].strip()[:80], int(prow["id"]), tid),
        )
    if icon_player_id:
        apply_icon_player(conn, tid, int(icon_player_id))