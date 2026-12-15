"""Excel / PNG exports for organiser and captains."""

import io
import sqlite3
from typing import List, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None

STATUS_COLORS = {
    "pool": (59, 130, 246),
    "sold": (34, 197, 94),
    "unsold": (249, 115, 22),
    "live": (244, 185, 66),
    "icon": (168, 85, 247),
}


def _players_rows(conn: sqlite3.Connection) -> List[Tuple]:
    return list(
        conn.execute(
            """
            SELECT p.name, p.phone, p.status, p.base_price, p.sold_price,
                t.display_name AS team_name
            FROM players p
            LEFT JOIN teams t ON t.id = p.team_id
            WHERE p.is_icon_player = 0
            ORDER BY p.batch_order, p.name COLLATE NOCASE
            """
        )
    )


def players_xlsx(conn: sqlite3.Connection) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Players"
    headers = ["Name", "Mobile", "Status", "Base price", "Sold price", "Team"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1E293B")
    fills = {
        "pool": PatternFill("solid", fgColor="DBEAFE"),
        "sold": PatternFill("solid", fgColor="DCFCE7"),
        "unsold": PatternFill("solid", fgColor="FFEDD5"),
        "live": PatternFill("solid", fgColor="FEF3C7"),
    }
    for row in _players_rows(conn):
        ws.append(list(row))
        status = row[2]
        fill = fills.get(status)
        if fill:
            for c in ws[ws.max_row]:
                c.fill = fill
    from openpyxl.utils import get_column_letter

    for i in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(i)].width = 18
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def bids_xlsx(conn: sqlite3.Connection) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Bids"
    ws.append(["Player", "Team", "Amount", "Bid time"])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1E293B")
    for r in conn.execute(
        """
        SELECT p.name, t.display_name, b.amount, b.created_at
        FROM bids b
        JOIN players p ON p.id = b.player_id
        JOIN teams t ON t.id = b.team_id
        ORDER BY b.id
        """
    ):
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def team_squad_csv(conn: sqlite3.Connection, team_id: int) -> str:
    import csv

    team = conn.execute("SELECT * FROM teams WHERE id = ?", (team_id,)).fetchone()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Team", team["display_name"] or ""])
    w.writerow(["Captain", (team["captain_name"] or "").strip()])
    w.writerow(["Purse total", int(team["purse_total"])])
    w.writerow(["Remaining", int(team["purse_remaining"])])
    w.writerow([])
    w.writerow(["Player", "Role", "Price (₹)"])
    for r in conn.execute(
        """
        SELECT name, status, COALESCE(sold_price, 0) AS price, is_icon_player
        FROM players WHERE team_id = ? AND status IN ('icon', 'sold')
        ORDER BY is_icon_player DESC, sold_price DESC, name
        """,
        (team_id,),
    ):
        role = "Icon" if r["is_icon_player"] else "Sold"
        w.writerow([r["name"], role, int(r["price"])])
    return buf.getvalue()


def team_squad_xlsx(conn: sqlite3.Connection, team_id: int) -> bytes:
    wb = Workbook()
    ws = wb.active
    team = conn.execute("SELECT * FROM teams WHERE id = ?", (team_id,)).fetchone()
    ws.title = (team["display_name"] or "Team")[:28]
    ws.append(["Team", team["display_name"]])
    ws.append(["Purse total", team["purse_total"]])
    ws.append(["Remaining", team["purse_remaining"]])
    ws.append([])
    ws.append(["Player", "Status", "Price"])
    for r in conn.execute(
        """
        SELECT name, status, COALESCE(sold_price, 0) AS price
        FROM players WHERE team_id = ? AND status IN ('icon', 'sold')
        ORDER BY is_icon_player DESC, sold_price DESC
        """,
        (team_id,),
    ):
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def players_png(conn: sqlite3.Connection) -> bytes:
    if not Image:
        raise RuntimeError("Pillow not installed")
    rows = list(
        conn.execute(
            """
            SELECT name, status FROM players
            WHERE is_icon_player = 0
            ORDER BY status, name COLLATE NOCASE
            """
        )
    )
    line_h = 28
    pad = 24
    title_h = 48
    w = 720
    h = title_h + pad * 2 + max(1, len(rows)) * line_h
    img = Image.new("RGB", (w, h), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 18)
        title_font = ImageFont.truetype("arialbd.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
        title_font = font
    draw.text((pad, pad), "YPL — Player list", fill=(244, 185, 66), font=title_font)
    y = title_h + pad
    for name, status in rows:
        rgb = STATUS_COLORS.get(status, (148, 163, 184))
        draw.rectangle([pad, y, pad + 14, y + 18], fill=rgb)
        label = f"{name}  ({status})"
        draw.text((pad + 22, y), label[:52], fill=(226, 232, 240), font=font)
        y += line_h
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()