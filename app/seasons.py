"""Per-year champions (winner / runner-up) for public tracker."""

import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List

def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_season_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS season_results (
            year INTEGER PRIMARY KEY,
            winner_name TEXT NOT NULL DEFAULT '',
            runner_up_name TEXT NOT NULL DEFAULT '',
            season_notes TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )
        """
    )


def list_season_results(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    ensure_season_table(conn)
    from app.archive import list_years

    years = list_years(conn)
    by_year = {
        int(r["year"]): dict(r)
        for r in conn.execute("SELECT * FROM season_results ORDER BY year DESC")
    }
    out = []
    for y in years:
        row = by_year.get(y, {})
        out.append(
            {
                "year": y,
                "winner_name": (row.get("winner_name") or "").strip(),
                "runner_up_name": (row.get("runner_up_name") or "").strip(),
                "season_notes": (row.get("season_notes") or "").strip(),
            }
        )
    for y, row in by_year.items():
        if y not in years:
            out.append(
                {
                    "year": y,
                    "winner_name": (row.get("winner_name") or "").strip(),
                    "runner_up_name": (row.get("runner_up_name") or "").strip(),
                    "season_notes": (row.get("season_notes") or "").strip(),
                }
            )
    out.sort(key=lambda x: x["year"], reverse=True)
    return out


def save_season_result(
    conn: sqlite3.Connection,
    year: int,
    winner_name: str,
    runner_up_name: str,
    season_notes: str = "",
) -> None:
    ensure_season_table(conn)
    y = max(2020, min(2100, int(year)))
    conn.execute(
        """
        INSERT INTO season_results (year, winner_name, runner_up_name, season_notes, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(year) DO UPDATE SET
            winner_name = excluded.winner_name,
            runner_up_name = excluded.runner_up_name,
            season_notes = excluded.season_notes,
            updated_at = excluded.updated_at
        """,
        (
            y,
            winner_name.strip()[:120],
            runner_up_name.strip()[:120],
            season_notes.strip()[:2000],
            _utcnow(),
        ),
    )


def delete_season_result(conn: sqlite3.Connection, year: int) -> None:
    ensure_season_table(conn)
    conn.execute("DELETE FROM season_results WHERE year = ?", (int(year),))