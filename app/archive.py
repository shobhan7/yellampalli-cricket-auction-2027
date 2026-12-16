"""Season snapshots — public tracker by year (2027, 2028, …)."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import DATA_DIR
from app.db import get_settings, row_to_dict
from app.live_snapshot import _name_key
from app.seasons import list_season_results


def _season_champions(conn: sqlite3.Connection) -> list:
    return list_season_results(conn)


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_archive_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS auction_year_snapshots (
            year INTEGER PRIMARY KEY,
            snapshot_json TEXT NOT NULL,
            archived_at TEXT NOT NULL
        )
        """
    )


def collect_live_snapshot(conn: sqlite3.Connection, year: int) -> Dict[str, Any]:
    settings = row_to_dict(get_settings(conn))
    teams_out: List[dict] = []
    for t in conn.execute(
        "SELECT * FROM teams WHERE is_active = 1 ORDER BY id"
    ).fetchall():
        td = row_to_dict(t)
        tid = int(t["id"])
        cap = _name_key(td.get("captain_name") or "")
        captain_named = bool((td.get("captain_name") or "").strip())
        members = []
        icon_n = 0
        captain_n = 0
        bought_n = 0
        cap_pid = int(td.get("captain_player_id") or 0)
        for r in conn.execute(
            """
            SELECT id, name, status, sold_price, is_icon_player
            FROM players WHERE team_id = ? AND status IN ('icon', 'sold', 'captain')
            ORDER BY is_icon_player DESC, status = 'captain' DESC, sold_price DESC, name
            """,
            (tid,),
        ).fetchall():
            is_icon = int(r["is_icon_player"] or 0) == 1
            st = r["status"]
            if st == "icon":
                icon_n += 1
            elif st == "captain":
                captain_n += 1
            else:
                bought_n += 1
            nm = r["name"]
            pid = int(r["id"])
            members.append(
                {
                    "id": pid,
                    "name": nm,
                    "status": st,
                    "sold_price": int(r["sold_price"] or 0),
                    "is_icon": is_icon,
                    "is_captain": st == "captain"
                    or bool(cap and _name_key(nm) == cap)
                    or (cap_pid and pid == cap_pid),
                }
            )
        spent = int(t["purse_total"]) - int(t["purse_remaining"])
        squad_max = int(settings.get("squad_max") or 16)
        teams_out.append(
            {
                **{k: td[k] for k in ("id", "display_name", "captain_name", "purse_total", "purse_remaining")},
                "spent": spent,
                "squad_count": icon_n + captain_n + bought_n,
                "squad_max": squad_max,
                "icon_count": icon_n,
                "bought_count": bought_n,
                "captain_count": captain_n,
                "captain_named": captain_named,
                "captain_on_roster": captain_n > 0,
                "members": members,
            }
        )
    sold = [
        row_to_dict(r)
        for r in conn.execute(
            """
            SELECT p.id, p.name, p.role, p.sold_price, p.base_price,
                t.display_name AS team_name, t.id AS team_id
            FROM players p
            LEFT JOIN teams t ON t.id = p.team_id
            WHERE p.status = 'sold' AND p.is_icon_player = 0
            ORDER BY p.id DESC
            """
        ).fetchall()
    ]
    recent_completed = sold[:12]
    unsold = [
        row_to_dict(r)
        for r in conn.execute(
            """
            SELECT id, name, base_price FROM players
            WHERE status = 'unsold' AND is_icon_player = 0 ORDER BY name
            """
        ).fetchall()
    ]
    bids: Dict[str, List[dict]] = {}
    for r in conn.execute(
        """
        SELECT p.id AS player_id, p.name AS player_name, t.display_name AS team_name,
            t.id AS team_id, b.amount, b.created_at
        FROM bids b
        JOIN players p ON p.id = b.player_id
        JOIN teams t ON t.id = b.team_id
        ORDER BY b.id
        """
    ):
        d = dict(r)
        key = str(d["player_id"])
        bids.setdefault(key, []).append(
            {
                "team_name": d["team_name"],
                "team_id": int(d["team_id"] or 0),
                "amount": int(d["amount"]),
                "created_at": d["created_at"],
            }
        )
    return {
        "year": year,
        "auction_status": settings.get("auction_status"),
        "headline": settings.get("live_headline") or "",
        "subtitle": settings.get("live_subtitle") or "",
        "ended_message": settings.get("auction_ended_message") or "",
        "tracker_info": settings.get("tracker_info_text") or "",
        "auction_scheduled_at": settings.get("auction_scheduled_at"),
        "season_champions": _season_champions(conn),
        "teams": teams_out,
        "sold": sold,
        "recent_completed": recent_completed,
        "unsold": unsold,
        "bids_by_player": bids,
        "archived_at": None,
        "live": True,
    }


def archive_season(conn: sqlite3.Connection) -> int:
    ensure_archive_table(conn)
    settings = get_settings(conn)
    year = int(settings["event_year"] or 2027)
    payload = collect_live_snapshot(conn, year)
    payload["archived_at"] = _utcnow()
    payload["live"] = False
    raw = json.dumps(payload, ensure_ascii=False)
    conn.execute(
        """
        INSERT INTO auction_year_snapshots (year, snapshot_json, archived_at)
        VALUES (?, ?, ?)
        ON CONFLICT(year) DO UPDATE SET
            snapshot_json = excluded.snapshot_json,
            archived_at = excluded.archived_at
        """,
        (year, raw, payload["archived_at"]),
    )
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    backup = DATA_DIR / f"season_{year}.json"
    backup.write_text(raw, encoding="utf-8")
    return year


def list_years(conn: sqlite3.Connection) -> List[int]:
    ensure_archive_table(conn)
    years = {
        int(r["year"])
        for r in conn.execute("SELECT year FROM auction_year_snapshots")
    }
    cur = int(get_settings(conn)["event_year"] or 2027)
    years.add(cur)
    return sorted(years, reverse=True)


def load_year(conn: sqlite3.Connection, year: int) -> Optional[Dict[str, Any]]:
    ensure_archive_table(conn)
    current = int(get_settings(conn)["event_year"] or 2027)
    if year == current:
        snap = collect_live_snapshot(conn, year)
        row = conn.execute(
            "SELECT archived_at FROM auction_year_snapshots WHERE year = ?", (year,)
        ).fetchone()
        if row:
            snap["archived_at"] = row["archived_at"]
        return snap
    row = conn.execute(
        "SELECT snapshot_json FROM auction_year_snapshots WHERE year = ?", (year,)
    ).fetchone()
    if row:
        data = json.loads(row["snapshot_json"])
        data["live"] = False
        return data
    backup = DATA_DIR / f"season_{year}.json"
    if backup.is_file():
        data = json.loads(backup.read_text(encoding="utf-8"))
        data["live"] = False
        return data
    return None