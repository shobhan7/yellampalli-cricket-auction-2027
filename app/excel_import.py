import csv
import io
import sqlite3
from typing import Any, List, Optional, Tuple

from app.db import get_settings, hash_password, normalize_phone

try:
    from openpyxl import load_workbook
except ImportError:
    load_workbook = None

# Each row: (name, phone, group_name)
PlayerRow = Tuple[str, str, str]


def parse_rows_from_upload(filename: str, content: bytes) -> List[PlayerRow]:
    """Return list of (name, phone, group). Group may be empty."""
    lower = filename.lower()
    rows: List[PlayerRow] = []
    if lower.endswith(".xlsx") or lower.endswith(".xlsm"):
        if not load_workbook:
            raise ValueError("Excel support not installed. Run: pip install openpyxl")
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.active
        header = None
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            cells = [str(c).strip() if c is not None else "" for c in row]
            if not any(cells):
                continue
            if i == 0 and _looks_like_header(cells):
                header = {_norm_key(cells[j]): j for j in range(len(cells))}
                continue
            name, phone, group = _extract_row(cells, header)
            if phone or name:
                rows.append((name, phone, group))
        wb.close()
    elif lower.endswith(".csv"):
        text = content.decode("utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(text))
        header = None
        for i, cells in enumerate(reader):
            cells = [c.strip() for c in cells]
            if not any(cells):
                continue
            if i == 0 and _looks_like_header(cells):
                header = {_norm_key(cells[j]): j for j in range(len(cells))}
                continue
            name, phone, group = _extract_row(cells, header)
            if phone or name:
                rows.append((name, phone, group))
    else:
        raise ValueError("Upload .xlsx or .csv only")
    return rows


def _norm_key(s: str) -> str:
    return s.lower().replace(" ", "").replace("_", "")


def _looks_like_header(cells: List[str]) -> bool:
    joined = " ".join(cells).lower()
    return "phone" in joined or "mobile" in joined or "name" in joined or "group" in joined


def _extract_row(cells: List[str], header: Any) -> PlayerRow:
    name, phone, group = "", "", ""
    if header:
        for key, idx in header.items():
            if idx >= len(cells):
                continue
            val = cells[idx]
            if key in ("phone", "mobile", "mobilenumber", "number"):
                phone = val
            elif key in ("name", "player", "playername"):
                name = val
            elif key in ("group", "batch", "pool", "auctiongroup", "teamgroup"):
                group = val
    if not phone and len(cells) >= 1:
        phone = cells[-1] if _digits(cells[-1]) else cells[0]
        name = cells[0] if len(cells) > 1 and cells[0] != phone else ""
    phone = normalize_phone(phone)
    return name.strip(), phone, group.strip()


def _digits(s: str) -> bool:
    d = "".join(c for c in s if c.isdigit())
    return len(d) >= 10


def _resolve_batch_id(
    conn: sqlite3.Connection, group_label: str, fallback: Optional[int]
) -> Optional[int]:
    if not group_label:
        return fallback
    label = group_label.strip()
    row = conn.execute(
        "SELECT id FROM auction_batches WHERE LOWER(TRIM(name)) = LOWER(TRIM(?))",
        (label,),
    ).fetchone()
    if row:
        return int(row["id"])
    mx = conn.execute(
        "SELECT COALESCE(MAX(sort_order), 0) AS m FROM auction_batches"
    ).fetchone()["m"]
    cur = conn.execute(
        "INSERT INTO auction_batches (name, sort_order) VALUES (?, ?)",
        (label, int(mx) + 1),
    )
    return int(cur.lastrowid)


def import_players(
    conn,
    rows: List[PlayerRow],
    batch_id: int | None,
) -> Tuple[int, int, List[str]]:
    settings = get_settings(conn)
    base = int(settings["default_base_price"])
    added, skipped = 0, 0
    errors: List[str] = []
    pending_n = 0
    for name, phone, group in rows:
        del group  # traditional auction: no groups
        if not name and not phone:
            continue
        if not phone or len(phone) < 10:
            pending_n += 1
            phone = f"PENDING{pending_n:03d}"
            plain = phone
        else:
            plain = phone
        if not name:
            name = f"Player {phone[-4:]}"
        exists = conn.execute("SELECT 1 FROM players WHERE phone = ?", (phone,)).fetchone()
        if exists:
            skipped += 1
            continue
        b_id = batch_id  # None unless admin chose a batch in form (legacy)
        conn.execute(
            """
            INSERT INTO players (
                name, phone, password_hash, password_plain_admin, base_price,
                batch_id, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'pool', datetime('now'))
            """,
            (name, phone, hash_password(plain), plain, base, b_id),
        )
        added += 1
    return added, skipped, errors