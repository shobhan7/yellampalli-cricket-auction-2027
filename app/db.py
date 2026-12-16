import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Generator, Optional

import bcrypt

from app.config import (
    DATA_DIR,
    DB_PATH,
    DEFAULT_BASE,
    DEFAULT_MIN_BID,
    DEFAULT_PURSE,
    DEFAULT_SQUAD_MAX,
    DEFAULT_SQUAD_MIN,
    DEFAULT_SQUAD_TARGET,
    UPLOAD_DIR,
)


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_phone(phone: str) -> str:
    digits = "".join(c for c in phone if c.isdigit())
    if len(digits) >= 10:
        return digits[-10:]
    return digits


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


@contextmanager
def get_conn() -> Generator[sqlite3.Connection, None, None]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA temp_store = MEMORY")
    conn.execute("PRAGMA cache_size = -64000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS event_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                purse_per_team INTEGER NOT NULL,
                default_base_price INTEGER NOT NULL,
                min_bid_step INTEGER NOT NULL,
                squad_min INTEGER NOT NULL,
                squad_max INTEGER NOT NULL,
                squad_target INTEGER NOT NULL,
                auction_scheduled_at TEXT,
                auction_status TEXT NOT NULL DEFAULT 'setup',
                active_batch_id INTEGER,
                sound_enabled INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS auction_batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                sort_order INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS teams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_label TEXT NOT NULL,
                display_name TEXT NOT NULL,
                logo_path TEXT,
                accent_color TEXT DEFAULT '#2563eb',
                purse_total INTEGER NOT NULL,
                purse_remaining INTEGER NOT NULL,
                captain_pin TEXT NOT NULL,
                captain_name TEXT,
                captain_phone TEXT
            );

            CREATE TABLE IF NOT EXISTS players (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                password_plain_admin TEXT NOT NULL,
                role TEXT,
                village TEXT,
                photo_path TEXT,
                base_price INTEGER NOT NULL,
                batch_id INTEGER REFERENCES auction_batches(id),
                batch_order INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pool',
                team_id INTEGER REFERENCES teams(id),
                sold_price INTEGER,
                is_icon_player INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS auction_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                current_player_id INTEGER,
                current_bid INTEGER NOT NULL DEFAULT 0,
                high_team_id INTEGER,
                lot_ends_at TEXT,
                paused INTEGER NOT NULL DEFAULT 0,
                paused_remaining_ms INTEGER
            );

            CREATE TABLE IF NOT EXISTS bids (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                player_id INTEGER NOT NULL,
                team_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS announcements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                pinned INTEGER NOT NULL DEFAULT 0,
                show_on_live INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS live_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nickname TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT NOT NULL,
                deleted INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS live_reactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                emoji_key TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_players_team_status ON players(team_id, status);
            CREATE INDEX IF NOT EXISTS idx_players_status ON players(status);
            CREATE INDEX IF NOT EXISTS idx_bids_player ON bids(player_id, id DESC);
            """
        )
        if not conn.execute("SELECT 1 FROM event_settings WHERE id = 1").fetchone():
            conn.execute(
                """
                INSERT INTO event_settings (
                    id, purse_per_team, default_base_price, min_bid_step,
                    squad_min, squad_max, squad_target, auction_status, updated_at
                ) VALUES (1, ?, ?, ?, ?, ?, ?, 'setup', ?)
                """,
                (
                    DEFAULT_PURSE,
                    DEFAULT_BASE,
                    DEFAULT_MIN_BID,
                    DEFAULT_SQUAD_MIN,
                    DEFAULT_SQUAD_MAX,
                    DEFAULT_SQUAD_TARGET,
                    _utcnow(),
                ),
            )
        if not conn.execute("SELECT 1 FROM auction_state WHERE id = 1").fetchone():
            conn.execute("INSERT INTO auction_state (id) VALUES (1)")
        if conn.execute("SELECT COUNT(*) AS c FROM teams").fetchone()["c"] == 0:
            for i, label in enumerate(["Team A", "Team B", "Team C", "Team D"], start=1):
                pin = f"{1000 + i}"
                conn.execute(
                    """
                    INSERT INTO teams (
                        admin_label, display_name, purse_total, purse_remaining, captain_pin
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (label, label, DEFAULT_PURSE, DEFAULT_PURSE, pin),
                )
        _ensure_column(conn, "event_settings", "lot_seconds", "INTEGER NOT NULL DEFAULT 30")
        _ensure_column(conn, "event_settings", "reactions_enabled", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "event_settings", "event_year", "INTEGER NOT NULL DEFAULT 2027")
        _ensure_column(conn, "event_settings", "num_teams", "INTEGER NOT NULL DEFAULT 4")
        _ensure_column(conn, "event_settings", "live_headline", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "event_settings", "live_subtitle", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "event_settings", "auction_ended_message", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "event_settings", "home_welcome_message", "TEXT NOT NULL DEFAULT ''")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS live_presence (
                viewer_id TEXT PRIMARY KEY,
                seen_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "UPDATE event_settings SET live_headline = 'Yellampalli Premier League Auction' "
            "WHERE id = 1 AND (live_headline IS NULL OR live_headline = '')"
        )
        _ensure_column(conn, "auction_state", "last_sale_json", "TEXT")
        _ensure_column(conn, "teams", "is_active", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "teams", "captain_player_id", "INTEGER")
        _ensure_column(conn, "event_settings", "tracker_info_text", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "event_settings", "site_theme", "TEXT NOT NULL DEFAULT 'ocean'")
        _ensure_column(conn, "event_settings", "admin_pin", "TEXT NOT NULL DEFAULT ''")
        # Traditional auction: no group queue
        conn.execute("UPDATE event_settings SET active_batch_id = NULL WHERE id = 1")
        from app.archive import ensure_archive_table
        from app.seasons import ensure_season_table

        ensure_archive_table(conn)
        ensure_season_table(conn)
        settings_row = get_settings(conn)
        sync_num_teams(conn, int(settings_row["num_teams"] or 4))


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def lot_seconds(conn: sqlite3.Connection) -> int:
    from app.config import LOT_SECONDS

    row = get_settings(conn)
    try:
        val = int(row["lot_seconds"])
    except (KeyError, TypeError, ValueError):
        return LOT_SECONDS
    return max(10, min(120, val))


def get_settings(conn: sqlite3.Connection) -> sqlite3.Row:
    return conn.execute("SELECT * FROM event_settings WHERE id = 1").fetchone()


def team_squad_count(conn: sqlite3.Connection, team_id: int) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS c FROM players
        WHERE team_id = ? AND status IN ('icon', 'sold', 'captain')
        """,
        (team_id,),
    ).fetchone()
    return int(row["c"])


# Players who may still go through the live auction block.
AUCTION_BLOCK_STATUSES = ("pool", "unsold", "live")


def auction_eligible_sql(extra: str = "") -> str:
    """SQL fragment: icon + captain slots are reserved and never auctioned."""
    base = (
        "is_icon_player = 0 AND status IN ('pool', 'unsold', 'live') "
        "AND status NOT IN ('icon', 'captain')"
    )
    return f"({base}){extra}"


def team_squad_summary(conn: sqlite3.Connection, team_id: int) -> dict:
    settings = get_settings(conn)
    squad_max = int(settings["squad_max"] or 16)
    icon_n = int(
        conn.execute(
            "SELECT COUNT(*) AS c FROM players WHERE team_id = ? AND status = 'icon'",
            (team_id,),
        ).fetchone()["c"]
    )
    captain_n = int(
        conn.execute(
            "SELECT COUNT(*) AS c FROM players WHERE team_id = ? AND status = 'captain'",
            (team_id,),
        ).fetchone()["c"]
    )
    bought_n = int(
        conn.execute(
            "SELECT COUNT(*) AS c FROM players WHERE team_id = ? AND status = 'sold'",
            (team_id,),
        ).fetchone()["c"]
    )
    total = icon_n + captain_n + bought_n
    return {
        "squad_count": total,
        "squad_max": squad_max,
        "icon_count": icon_n,
        "captain_count": captain_n,
        "bought_count": bought_n,
    }


def max_bid_for_team(
    conn: sqlite3.Connection, team_id: int, purse_override: Optional[int] = None
) -> int:
    settings = get_settings(conn)
    team = conn.execute("SELECT purse_remaining FROM teams WHERE id = ?", (team_id,)).fetchone()
    if not team:
        return 0
    purse = int(purse_override if purse_override is not None else team["purse_remaining"])
    squad = team_squad_count(conn, team_id)
    squad_min = int(settings["squad_min"])
    base = int(settings["default_base_price"])
    squad_max = int(settings["squad_max"])
    if squad >= squad_max:
        return 0
    slots_after = squad + 1
    still_need = max(0, squad_min - slots_after)
    reserve = still_need * base
    return max(0, purse - reserve)


def row_to_dict(row: Optional[sqlite3.Row]) -> Any:
    if row is None:
        return None
    return dict(row)


def sync_num_teams(conn: sqlite3.Connection, n: int) -> None:
    n = max(2, min(4, int(n)))
    for row in conn.execute("SELECT id FROM teams ORDER BY id"):
        active = 1 if int(row["id"]) <= n else 0
        conn.execute("UPDATE teams SET is_active = ? WHERE id = ?", (active, row["id"]))
    conn.execute(
        "UPDATE event_settings SET num_teams = ?, updated_at = ? WHERE id = 1",
        (n, _utcnow()),
    )