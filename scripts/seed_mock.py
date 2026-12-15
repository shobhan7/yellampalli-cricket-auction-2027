"""Load mock players for dry-run. Run from project root: py scripts/seed_mock.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db import get_conn, hash_password, init_db, normalize_phone

NAMES = [
    ("Ravi Kumar", "9876500001"),
    ("Suresh Babu", "9876500002"),
    ("Anil Reddy", "9876500003"),
    ("Prasad Rao", "9876500004"),
    ("Venkat", "9876500005"),
    ("Kiran", "9876500006"),
    ("Mahesh", "9876500007"),
    ("Naveen", "9876500008"),
    ("Charan", "9876500009"),
    ("Arjun", "9876500010"),
    ("Vijay", "9876500011"),
    ("Sai", "9876500012"),
]


def main() -> None:
    init_db()
    with get_conn() as conn:
        batches = [r["id"] for r in conn.execute("SELECT id FROM auction_batches ORDER BY sort_order").fetchall()]
        for i, (name, phone) in enumerate(NAMES):
            phone = normalize_phone(phone)
            exists = conn.execute("SELECT 1 FROM players WHERE phone = ?", (phone,)).fetchone()
            if exists:
                continue
            batch_id = batches[i % len(batches)] if batches else None
            conn.execute(
                """
                INSERT INTO players (
                    name, phone, password_hash, password_plain_admin, base_price,
                    batch_id, batch_order, status, created_at
                ) VALUES (?, ?, ?, ?, 20000, ?, ?, 'pool', datetime('now'))
                """,
                (name, phone, hash_password(phone), phone, batch_id, i),
            )
        conn.execute(
            "UPDATE event_settings SET auction_scheduled_at = ? WHERE id = 1",
            ("2027-01-14T09:00:00",),
        )
    print("Mock players added. Login: name + mobile, password = mobile.")
    print("Admin: admin / admin123")
    print("Captain PINs: 1001-1004 (default teams)")


if __name__ == "__main__":
    main()