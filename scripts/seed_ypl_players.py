"""Load YPL 2027 player roster. Run: py scripts/seed_ypl_players.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db import get_conn, hash_password, init_db, normalize_phone

# (name, mobile or empty — empty gets pending phone admin must fix)
ROSTER = [
    ("A.Dheeraj", ""),
    ("A.Madhan", "9440964526"),
    ("A.Vamsi", "8639421116"),
    ("B.Dinesh", "9000714955"),
    ("B.Nithish", "9959170812"),
    ("B.Prasad", "9916999877"),
    ("B.Rakesh", "7671076300"),
    ("B.Sreenadh", "9392872493"),
    ("B.Venkatesh", "9901349627"),
    ("C.Nani", "9908052361"),
    ("T.DINESH", "7411158252"),
    ("G.Lokesh", "9844235236"),
    ("Honey", ""),
    ("J.Jyotheesh", "7989433985"),
    ("J.Prudhvi", "8686870257"),
    ("P.Jagadeesh", "9010012095"),
    ("K.Bharath", "9110315984"),
    ("K.Dorababu", "9398592902"),
    ("K.Mohan", "8801325332"),
    ("K.Rajesh", "7569431369"),
    ("M.Ganesh", "7416328722"),
    ("M.Mahesh", "9494366530"),
    ("M.Sashank", ""),
    ("Mouli", ""),
    ("Mounish", "7993175737"),
    ("N.Devaji", "7989111613"),
    ("P.Anil", "9491375674"),
    ("P.Dayakar", "8105214733"),
    ("P.Deekshith", ""),
    ("P.Dileep", "9392248502"),
    ("P.Giri", "9989257747"),
    ("P.Guna", "9985614568"),
    ("P.Manoj", "8074605224"),
    ("P.Mukesh", "9381135574"),
    ("P.Pratap", "9900940700"),
    ("P.Sunil", "9632614121"),
    ("PAVAN", "8978336460"),
    ("R.Deepak", "7815908238"),
    ("S.Bhanu", "9989059256"),
    ("S.Bharath", "9989011707"),
    ("S.Dileep", "7815853709"),
    ("S.Manoj", "9392709475"),
    ("S.Reavanth", "6300124658"),
    ("S.Yogesh", "8247031208"),
    ("P.Satheesh", "9916578984"),
    ("T.uday", "9740606602"),
    ("V.Nandu", "9014347362"),
    ("V.Yasmith", ""),
]


def main() -> None:
    init_db()
    pending = 0
    with get_conn() as conn:
        conn.execute("UPDATE event_settings SET active_batch_id = NULL WHERE id = 1")
        for i, (name, mobile) in enumerate(ROSTER):
            if mobile.strip():
                phone = normalize_phone(mobile)
                pwd = phone
            else:
                pending += 1
                phone = f"PENDING{pending:03d}"
                pwd = phone
            exists = conn.execute("SELECT id FROM players WHERE phone = ?", (phone,)).fetchone()
            if exists:
                conn.execute("UPDATE players SET name = ? WHERE id = ?", (name, exists["id"]))
                continue
            conn.execute(
                """
                INSERT INTO players (
                    name, phone, password_hash, password_plain_admin, base_price,
                    batch_id, batch_order, status, created_at
                ) VALUES (?, ?, ?, ?, 20000, NULL, ?, 'pool', datetime('now'))
                """,
                (name, phone, hash_password(pwd), pwd, i),
            )
    print(f"Roster loaded ({len(ROSTER)} players). Password = mobile for listed numbers.")
    print("Players without mobile use PENDINGxxx — edit phone in admin before they log in.")


if __name__ == "__main__":
    main()