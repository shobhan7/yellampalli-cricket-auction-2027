"""Load default YPL roster when database has no players (e.g. fresh Render disk)."""

import csv
from pathlib import Path

from app.db import get_conn, hash_password, init_db, normalize_phone

ROSTER_CSV = Path(__file__).resolve().parents[1] / "docs" / "ypl-roster-2027.csv"


def ensure_default_roster() -> None:
    if not ROSTER_CSV.is_file():
        return
    init_db()
    with get_conn() as conn:
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM players WHERE is_icon_player = 0"
        ).fetchone()["c"]
        if int(n) > 0:
            return
        pending = 0
        order = 0
        with ROSTER_CSV.open(newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                name = (row.get("name") or "").strip()
                if not name:
                    continue
                phone_raw = (row.get("phone") or "").strip()
                if phone_raw:
                    phone = normalize_phone(phone_raw)
                    pwd = phone
                else:
                    pending += 1
                    phone = f"PENDING{pending:03d}"
                    pwd = phone
                conn.execute(
                    """
                    INSERT INTO players (
                        name, phone, password_hash, password_plain_admin, base_price,
                        batch_id, batch_order, status, created_at
                    ) VALUES (?, ?, ?, ?, 20000, NULL, ?, 'pool', datetime('now'))
                    """,
                    (name, phone, hash_password(pwd), pwd, order),
                )
                order += 1