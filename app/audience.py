"""Live page viewers — stored in SQLite so Render multi-worker counts work."""

from datetime import datetime, timedelta, timezone

from app.db import get_conn

_TTL_SEC = 45


def touch(viewer_id: str) -> None:
    if not viewer_id:
        return
    now = datetime.now(timezone.utc).isoformat()
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=_TTL_SEC)).isoformat()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO live_presence (viewer_id, seen_at) VALUES (?, ?)
            ON CONFLICT(viewer_id) DO UPDATE SET seen_at = excluded.seen_at
            """,
            (viewer_id, now),
        )
        conn.execute("DELETE FROM live_presence WHERE seen_at < ?", (cutoff,))


def watching_count() -> int:
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=_TTL_SEC)).isoformat()
    with get_conn() as conn:
        conn.execute("DELETE FROM live_presence WHERE seen_at < ?", (cutoff,))
        row = conn.execute("SELECT COUNT(*) AS c FROM live_presence").fetchone()
        return int(row["c"]) if row else 0