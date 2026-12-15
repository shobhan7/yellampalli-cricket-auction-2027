import csv
import io
import secrets
from urllib.parse import quote_plus
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import auction_logic
from app.config import ADMIN_PIN, DATA_DIR, SECRET_KEY, UPLOAD_DIR
from app.excel_import import import_players, parse_rows_from_upload
from app.db import (
    get_conn,
    get_settings,
    hash_password,
    init_db,
    lot_seconds as lot_seconds_setting,
    normalize_phone,
    sync_num_teams,
    verify_password,
)
from app.live_snapshot import build_captain_snapshot, build_live_snapshot

BASE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE / "templates"))


def _inr(n) -> str:
    try:
        return f"₹{int(n):,}"
    except (TypeError, ValueError):
        return "₹0"


templates.env.filters["inr"] = _inr

app = FastAPI(title="Yellampalli Cricket Auction 2027")
# Netlify (or other proxy) → Render needs correct scheme/host for cookies and redirects
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts="*")
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, max_age=60 * 60 * 24 * 14)

# Must exist before StaticFiles mount (WSL data dir is created in start-wsl.sh)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")


def _prepare_captain_room(room: dict) -> dict:
    """Pre-format money for templates (no Jinja filters needed)."""
    team = room["team"]
    st = room.get("state") or {}
    cp = room.get("current_player")
    bid_now = int(st.get("current_bid") or 0)
    base = int(cp["base_price"] or 0) if cp else 0
    anchor = bid_now if st.get("high_team_id") else base
    steps = [1000, 2000, 5000, 10000, 20000]
    buttons = room.get("bid_buttons") or []
    if not buttons:
        max_b = int(room.get("max_bid") or 0)
        buttons = [
            {"value": anchor + s, "label": f"₹{anchor + s:,}"}
            for s in steps
            if anchor + s <= max_b
        ][:6]
    room["view"] = {
        "purse": _inr(team.get("purse_remaining")),
        "max_bid": _inr(room.get("max_bid")),
        "spent": _inr(room.get("spent")),
        "bid_now": _inr(bid_now),
        "anchor": anchor,
        "bid_buttons": buttons,
    }
    for p in room.get("players") or []:
        p["price_label"] = _inr(p["sold_price"]) if p.get("sold_price") else "—"
    for b in room.get("recent_bids") or []:
        b["amount_label"] = _inr(b.get("amount"))
    return room


def _log_exception(exc: BaseException) -> None:
    import traceback
    from app.config import DATA_DIR

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / "last_error.log"
    path.write_text(traceback.format_exc(), encoding="utf-8")


@app.exception_handler(Exception)
async def show_server_error(request: Request, exc: Exception):
    if isinstance(exc, StarletteHTTPException):
        return HTMLResponse(str(exc.detail), status_code=exc.status_code)
    _log_exception(exc)
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": "server", "detail": str(exc)[:300]}, status_code=500)
    return HTMLResponse(
        f"<h1>Server error</h1><pre>{exc!s}</pre>"
        f"<p>Details saved to data/last_error.log — share with support.</p>"
        f'<p><a href="/logout">Logout</a> · <a href="/">Home</a></p>',
        status_code=500,
    )


def _branding() -> dict:
    with get_conn() as conn:
        s = dict(get_settings(conn))
    return {
        "event_year": int(s.get("event_year") or 2027),
        "num_teams": int(s.get("num_teams") or 4),
    }


templates.env.globals["branding"] = _branding

@app.on_event("startup")
def startup() -> None:
    init_db()
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _scheduled_for_input(iso: Optional[str]) -> str:
    if not iso:
        return ""
    return iso.replace(" ", "T")[:16]


def _admin_ok(request: Request) -> bool:
    return request.session.get("role") == "admin"


LIVE_HALL = "/live"


def _live_redirect(msg: Optional[str] = None) -> RedirectResponse:
    url = LIVE_HALL
    if msg:
        url += "?" + "msg=" + quote_plus(msg[:120])
    return RedirectResponse(url, status_code=303)


def _after_auction_action(request: Request, msg: Optional[str] = None) -> RedirectResponse:
    referer = request.headers.get("referer") or ""
    if "/live" in referer:
        return _live_redirect(msg)
    url = "/admin"
    if msg:
        url += "?msg=" + quote_plus(msg[:120])
    return RedirectResponse(url, status_code=303)


def _admin_pool_data(conn, settings: dict) -> dict:
    del settings
    pool = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM players WHERE status = 'pool' ORDER BY batch_order, id"
        ).fetchall()
    ]
    pool_all = [
        dict(r)
        for r in conn.execute(
            """
            SELECT id, name, phone, status FROM players
            WHERE status IN ('pool', 'unsold')
            ORDER BY CASE status WHEN 'pool' THEN 0 ELSE 1 END, batch_order, id
            """
        ).fetchall()
    ]
    unsold_list = [
        dict(r)
        for r in conn.execute(
            "SELECT id, name FROM players WHERE status = 'unsold' ORDER BY id DESC LIMIT 50"
        ).fetchall()
    ]
    return {
        "pool": pool,
        "pool_all": pool_all,
        "batches": [],
        "next_in_pool": pool[0] if pool else None,
        "unsold_list": unsold_list,
    }


def _captain_team(request: Request) -> Optional[int]:
    if request.session.get("role") == "captain":
        return request.session.get("team_id")
    return None


def _session_role(request: Request) -> Optional[str]:
    return request.session.get("role")


def _logout_response(request: Request) -> RedirectResponse:
    role = request.session.get("role")
    request.session.clear()
    if role == "captain":
        dest = "/captain/login"
    elif role == "player":
        dest = "/player/login"
    else:
        dest = "/"
    resp = RedirectResponse(dest, status_code=303)
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _redirect_if_logged_in(request: Request) -> Optional[RedirectResponse]:
    role = _session_role(request)
    if role == "admin":
        return RedirectResponse("/admin", status_code=302)
    if role == "captain":
        return RedirectResponse("/captain", status_code=302)
    if role == "player":
        return RedirectResponse("/player", status_code=302)
    return None


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    with get_conn() as conn:
        settings = dict(get_settings(conn))
        posts = [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM announcements
                WHERE pinned = 1 OR show_on_live = 1
                ORDER BY pinned DESC, id DESC LIMIT 8
                """
            ).fetchall()
        ]
        roster = [
            dict(r)
            for r in conn.execute(
                """
                SELECT name, status FROM players
                WHERE is_icon_player = 0
                ORDER BY name COLLATE NOCASE
                """
            ).fetchall()
        ]
        total = len(roster)
        sold = sum(1 for p in roster if p["status"] == "sold")
        pool_n = sum(1 for p in roster if p["status"] == "pool")
        unsold = sum(1 for p in roster if p["status"] == "unsold")
    return templates.TemplateResponse(
        "home.html",
        {
            "request": request,
            "settings": settings,
            "posts": posts,
            "roster": roster,
            "roster_stats": {
                "total": total,
                "sold": sold,
                "pool": pool_n,
                "unsold": unsold,
            },
        },
    )


@app.get("/live", response_class=HTMLResponse)
def live_page(request: Request, msg: Optional[str] = None):
    ctx = {"request": request, "is_admin": _admin_ok(request), "flash_msg": None}
    if msg:
        ctx["flash_msg"] = msg.replace("+", " ")
    if ctx["is_admin"]:
        ctx["snap"] = build_live_snapshot(include_admin=True)
        with get_conn() as conn:
            settings = dict(get_settings(conn))
            state = dict(conn.execute("SELECT * FROM auction_state WHERE id = 1").fetchone())
            ctx["settings"] = settings
            ctx["state"] = state
            ctx["lot_seconds"] = lot_seconds_setting(conn)
            ctx["scheduled_input"] = _scheduled_for_input(settings.get("auction_scheduled_at"))
            ctx.update(_admin_pool_data(conn, settings))
    return templates.TemplateResponse("live.html", ctx)


@app.get("/api/live")
def api_live(request: Request):
    snap = build_live_snapshot(include_admin=_admin_ok(request))
    return JSONResponse(snap)


@app.post("/api/react")
def api_react(emoji_key: str = Form(...)):
    if emoji_key not in ("fire", "clap", "wow", "heart", "six"):
        return JSONResponse({"ok": False}, status_code=400)
    with get_conn() as conn:
        settings = get_settings(conn)
        try:
            reactions_on = int(settings["reactions_enabled"])
        except (KeyError, TypeError):
            reactions_on = 1
        if settings and not reactions_on:
            return JSONResponse({"ok": False, "error": "reactions_off"}, status_code=403)
        conn.execute(
            "INSERT INTO live_reactions (emoji_key, created_at) VALUES (?, datetime('now'))",
            (emoji_key,),
        )
    return JSONResponse({"ok": True})


# --- Player ---
@app.get("/player/login", response_class=HTMLResponse)
def player_login_get(request: Request):
    redir = _redirect_if_logged_in(request)
    if redir:
        return redir
    return templates.TemplateResponse("player_login.html", {"request": request, "error": None})


@app.post("/player/login")
def player_login_post(request: Request, mobile: str = Form(...), password: str = Form("")):
    phone = normalize_phone(mobile)
    with get_conn() as conn:
        p = conn.execute("SELECT * FROM players WHERE phone = ?", (phone,)).fetchone()
        if not p:
            return templates.TemplateResponse(
                "player_login.html",
                {"request": request, "error": "Mobile not registered for this auction"},
                status_code=401,
            )
        pwd = (password or "").strip()
        if pwd:
            ok = verify_password(pwd, p["password_hash"])
        else:
            ok = verify_password(phone, p["password_hash"])
        if not ok:
            return templates.TemplateResponse(
                "player_login.html",
                {"request": request, "error": "Wrong password — ask the organiser"},
                status_code=401,
            )
        request.session.clear()
        request.session["role"] = "player"
        request.session["player_id"] = p["id"]
    return RedirectResponse("/player", status_code=303)


@app.get("/player", response_class=HTMLResponse)
def player_dashboard(request: Request):
    if request.session.get("role") != "player":
        return RedirectResponse("/player/login")
    with get_conn() as conn:
        p = dict(
            conn.execute(
                "SELECT * FROM players WHERE id = ?", (request.session["player_id"],)
            ).fetchone()
        )
        team_name = None
        if p.get("team_id"):
            t = conn.execute(
                "SELECT display_name FROM teams WHERE id = ?", (p["team_id"],)
            ).fetchone()
            team_name = t["display_name"] if t else None
    team_id = p.get("team_id")
    body_team = int(team_id) if team_id else 0
    return templates.TemplateResponse(
        "player_dashboard.html",
        {
            "request": request,
            "player": p,
            "team_name": team_name,
            "player_team_class": f"team-theme-{body_team}" if body_team else "",
        },
    )


@app.get("/api/player/room")
def api_player_room(request: Request):
    if request.session.get("role") != "player":
        return JSONResponse({"error": "auth"}, status_code=401)
    from app.player_snapshot import build_player_snapshot

    snap = build_player_snapshot(int(request.session["player_id"]))
    return JSONResponse(snap)


# --- Captain ---
@app.get("/captain/login", response_class=HTMLResponse)
def captain_login_get(request: Request):
    if request.session.get("role") == "captain":
        return RedirectResponse("/captain", status_code=302)
    if request.session.get("role") in ("admin", "player"):
        return _redirect_if_logged_in(request)
    return templates.TemplateResponse("captain_login.html", {"request": request, "error": None})


@app.post("/captain/login")
def captain_login_post(request: Request, pin: str = Form(...)):
    with get_conn() as conn:
        team = conn.execute(
            "SELECT * FROM teams WHERE captain_pin = ? AND is_active = 1",
            (pin.strip(),),
        ).fetchone()
        if not team:
            return templates.TemplateResponse(
                "captain_login.html",
                {"request": request, "error": "Invalid PIN"},
                status_code=401,
            )
        request.session.clear()
        request.session["role"] = "captain"
        request.session["team_id"] = team["id"]
        request.session["team_label"] = team["display_name"] or team["admin_label"]
    return RedirectResponse("/captain", status_code=303)


@app.post("/captain")
def captain_hub_post(request: Request):
    """Some clients incorrectly POST here after login redirect — send them to GET."""
    return RedirectResponse("/captain", status_code=303)


@app.get("/captain", response_class=HTMLResponse)
def captain_hub(request: Request):
    tid = _captain_team(request)
    if not tid:
        return RedirectResponse("/captain/login", status_code=303)
    try:
        room = build_captain_snapshot(int(tid))
    except Exception as exc:
        return templates.TemplateResponse(
            "captain_error.html",
            {"request": request, "message": str(exc)[:200]},
            status_code=500,
        )
    if not room.get("team"):
        request.session.clear()
        return RedirectResponse("/captain/login", status_code=303)
    request.session["team_label"] = room["team"].get("display_name") or room["team"].get(
        "admin_label", "Team"
    )
    room = _prepare_captain_room(room)
    return templates.TemplateResponse(
        "captain.html", {"request": request, "team_id": int(tid), "room": room}
    )


@app.get("/api/captain/room")
def api_captain_room(request: Request):
    tid = _captain_team(request)
    if not tid:
        return JSONResponse({"error": "auth"}, status_code=401)
    try:
        room = build_captain_snapshot(int(tid))
    except Exception as exc:
        return JSONResponse({"error": "server", "detail": str(exc)[:200]}, status_code=500)
    if not room.get("team"):
        return JSONResponse({"error": "auth"}, status_code=401)
    return JSONResponse(room)


@app.get("/health")
def health():
    return JSONResponse({"ok": True})


@app.get("/ping")
def ping():
    return HTMLResponse("ok")


@app.post("/captain/bid")
def captain_bid(request: Request, amount: int = Form(...)):
    tid = _captain_team(request)
    if not tid:
        return RedirectResponse("/captain/login", status_code=303)
    with get_conn() as conn:
        state = conn.execute("SELECT current_player_id FROM auction_state WHERE id = 1").fetchone()
        if not state["current_player_id"]:
            return RedirectResponse("/captain?err=no_lot", status_code=303)
        pid = state["current_player_id"]
    ok, msg = auction_logic.place_bid(tid, amount, pid)
    q = "" if ok else f"?err={msg[:80]}"
    return RedirectResponse(f"/captain{q}", status_code=303)


@app.post("/captain/team")
def captain_team_update(request: Request, display_name: str = Form(...)):
    tid = _captain_team(request)
    if not tid:
        return RedirectResponse("/captain/login", status_code=303)
    with get_conn() as conn:
        conn.execute(
            "UPDATE teams SET display_name = ? WHERE id = ?",
            (display_name.strip(), tid),
        )
    request.session["team_label"] = display_name.strip()
    return RedirectResponse("/captain", status_code=303)


@app.get("/captain/export")
def captain_export(request: Request):
    tid = _captain_team(request)
    if not tid:
        return RedirectResponse("/captain/login")
    output = io.StringIO()
    w = csv.writer(output)
    with get_conn() as conn:
        team = dict(conn.execute("SELECT * FROM teams WHERE id = ?", (tid,)).fetchone())
        w.writerow(["Team", team["display_name"]])
        w.writerow(["Purse total", team["purse_total"]])
        w.writerow(["Remaining", team["purse_remaining"]])
        w.writerow([])
        w.writerow(["Player", "Status", "Price"])
        for r in conn.execute(
            """
            SELECT name, status, COALESCE(sold_price, 0) AS price
            FROM players WHERE team_id = ? AND status IN ('icon', 'sold')
            """,
            (tid,),
        ):
            w.writerow([r["name"], r["status"], r["price"]])
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=my_team.csv"},
    )


# --- Admin ---
@app.get("/admin/login", response_class=HTMLResponse)
def admin_login_get(request: Request):
    if request.session.get("role") == "admin":
        return RedirectResponse("/admin", status_code=302)
    if request.session.get("role") in ("captain", "player"):
        return _redirect_if_logged_in(request)
    return templates.TemplateResponse(
        "admin_login.html", {"request": request, "pin_error": None}
    )


def _admin_login_success(request: Request) -> RedirectResponse:
    request.session.clear()
    request.session["role"] = "admin"
    return RedirectResponse(LIVE_HALL, status_code=303)


@app.get("/admin/login-pin")
def admin_login_pin_get():
    return RedirectResponse("/admin/login", status_code=302)


@app.post("/admin/login")
def admin_login_post(request: Request, pin: str = Form(...)):
    pin = pin.strip()
    if pin == ADMIN_PIN:
        return _admin_login_success(request)
    return templates.TemplateResponse(
        "admin_login.html",
        {"request": request, "pin_error": "Invalid admin PIN"},
        status_code=401,
    )


@app.post("/admin/login-pin")
def admin_login_pin_post(request: Request, pin: str = Form(...)):
    return admin_login_post(request, pin=pin)


@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(request: Request, import_msg: Optional[str] = None, msg: Optional[str] = None):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login")
    try:
        snap = build_live_snapshot(include_admin=True)
    except Exception:
        snap = {
            "current_player": None,
            "state": {"current_bid": 0, "paused": 0},
            "recent_bids": [],
        }
    with get_conn() as conn:
        settings = dict(get_settings(conn))
        teams = [
            dict(r)
            for r in conn.execute("SELECT * FROM teams ORDER BY id").fetchall()
        ]
        players = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM players WHERE is_icon_player = 0 ORDER BY batch_order, name"
            ).fetchall()
        ]
        state = dict(conn.execute("SELECT * FROM auction_state WHERE id = 1").fetchone())
        posts = [dict(r) for r in conn.execute("SELECT * FROM announcements ORDER BY id DESC").fetchall()]
        pool_ctx = _admin_pool_data(conn, settings)
        pool = pool_ctx["pool"]
        pool_all = pool_ctx["pool_all"]
        unsold_list = pool_ctx["unsold_list"]
        next_in_pool = pool_ctx["next_in_pool"]
        icons = [
            dict(r)
            for r in conn.execute(
                "SELECT p.*, t.display_name AS team_name FROM players p "
                "LEFT JOIN teams t ON t.id = p.team_id WHERE p.is_icon_player = 1"
            ).fetchall()
        ]
        sold_list = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.name, p.sold_price, t.display_name AS team_name
                FROM players p LEFT JOIN teams t ON t.id = p.team_id
                WHERE p.status = 'sold' ORDER BY p.id DESC LIMIT 50
                """
            ).fetchall()
        ]
        lot_sec = lot_seconds_setting(conn)
        team_squads = {}
        for t in teams:
            if t.get("is_active"):
                team_squads[t["id"]] = [
                    dict(r)
                    for r in conn.execute(
                        """
                        SELECT id, name, status, sold_price, is_icon_player
                        FROM players WHERE team_id = ?
                        ORDER BY is_icon_player DESC, sold_price DESC, name
                        """,
                        (t["id"],),
                    ).fetchall()
                ]
        pick_pool = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, name, status FROM players
                WHERE is_icon_player = 0 AND status IN ('pool', 'unsold')
                ORDER BY name
                """
            ).fetchall()
        ]
    try:
        return templates.TemplateResponse(
            "admin.html",
            {
                "request": request,
                "settings": settings,
                "lot_seconds": lot_sec,
                "unsold_list": unsold_list,
                "scheduled_input": _scheduled_for_input(settings.get("auction_scheduled_at")),
                "teams": teams,
                "team_squads": team_squads,
                "pick_pool": pick_pool,
                "players": players,
                "batches": [],
                "state": state,
                "pool": pool,
                "posts": posts,
                "icons": icons,
                "snap": snap,
                "import_msg": import_msg,
                "flash_msg": msg.replace("+", " ") if msg else None,
                "next_in_pool": next_in_pool,
                "sold_list": sold_list,
                "pool_all": pool_all,
            },
        )
    except Exception as exc:
        return templates.TemplateResponse(
            "admin_error.html",
            {"request": request, "message": str(exc)[:200]},
            status_code=500,
        )


@app.post("/admin/settings/reactions")
def admin_reactions_toggle(request: Request, enabled: int = Form(1)):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        conn.execute(
            "UPDATE event_settings SET reactions_enabled = ?, updated_at = datetime('now') WHERE id = 1",
            (1 if enabled else 0,),
        )
    msg = "Reactions on" if enabled else "Reactions off"
    return _after_auction_action(request, msg)


@app.post("/admin/settings/lot-seconds")
def admin_lot_seconds_post(request: Request, lot_seconds: int = Form(...)):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    secs = max(10, min(120, int(lot_seconds)))
    with get_conn() as conn:
        conn.execute(
            "UPDATE event_settings SET lot_seconds = ?, updated_at = datetime('now') WHERE id = 1",
            (secs,),
        )
    return _after_auction_action(request, f"Timer set to {secs} seconds per lot")


@app.post("/admin/settings")
def admin_settings(
    request: Request,
    purse_per_team: int = Form(...),
    default_base_price: int = Form(...),
    min_bid_step: int = Form(...),
    squad_min: int = Form(...),
    squad_max: int = Form(...),
    squad_target: int = Form(...),
    auction_scheduled_at: str = Form(""),
    active_batch_id: str = Form(""),
    event_year: int = Form(2027),
    num_teams: int = Form(4),
    live_headline: str = Form(""),
    live_subtitle: str = Form(""),
    auction_ended_message: str = Form(""),
    return_to: str = Form(""),
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    batch_val = None
    sched = auction_scheduled_at.strip() or None
    if sched and len(sched) == 16:
        sched = sched + ":00"
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE event_settings SET purse_per_team = ?, default_base_price = ?,
                min_bid_step = ?, squad_min = ?, squad_max = ?, squad_target = ?,
                auction_scheduled_at = ?, active_batch_id = ?,
                event_year = ?, live_headline = ?, live_subtitle = ?,
                auction_ended_message = ?,
                updated_at = datetime('now') WHERE id = 1
            """,
            (
                purse_per_team,
                default_base_price,
                min_bid_step,
                squad_min,
                squad_max,
                squad_target,
                sched,
                batch_val,
                max(2024, min(2100, int(event_year))),
                live_headline.strip()[:200],
                live_subtitle.strip()[:300],
                auction_ended_message.strip()[:4000],
            ),
        )
        sync_num_teams(conn, num_teams)
        for t in conn.execute("SELECT id, purse_remaining, purse_total FROM teams WHERE is_active = 1").fetchall():
            spent = t["purse_total"] - t["purse_remaining"]
            conn.execute(
                "UPDATE teams SET purse_total = ?, purse_remaining = ? WHERE id = ?",
                (purse_per_team, purse_per_team - spent, t["id"]),
            )
    dest = LIVE_HALL if return_to.strip() == "live" else "/admin"
    return RedirectResponse(dest, status_code=303)


@app.post("/admin/player/add")
def admin_player_add(
    request: Request,
    mobile: str = Form(""),
    name: str = Form(""),
    base_price: int = Form(20000),
    batch_id: str = Form(""),
    return_to: str = Form(""),
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    display = name.strip() or "New player"
    phone = normalize_phone(mobile) if mobile.strip() else ""
    if len(phone) < 10:
        with get_conn() as conn:
            n = conn.execute("SELECT COUNT(*) AS c FROM players WHERE phone LIKE 'PENDING%'").fetchone()["c"]
        phone = f"PENDING{int(n) + 1:03d}"
        plain = phone
    else:
        plain = phone
    b_id = None
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO players (
                name, phone, password_hash, password_plain_admin, base_price,
                batch_id, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'pool', datetime('now'))
            """,
            (display, phone, hash_password(plain), plain, base_price, b_id),
        )
    dest = LIVE_HALL if return_to.strip() == "live" else "/admin"
    return RedirectResponse(dest + "?msg=Player+added", status_code=303)


@app.post("/admin/players/import")
async def admin_players_import(
    request: Request,
    file: UploadFile = File(...),
    batch_id: str = Form(""),
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    content = await file.read()
    try:
        rows = parse_rows_from_upload(file.filename or "upload.xlsx", content)
    except ValueError as e:
        return RedirectResponse(f"/admin?import_msg={str(e)[:80]}", status_code=303)
    b_id = int(batch_id) if batch_id.strip().isdigit() else None
    with get_conn() as conn:
        added, skipped, errs = import_players(conn, rows, b_id)
    msg = f"Imported {added}, skipped duplicates {skipped}"
    if errs:
        msg += f" ({len(errs)} warnings)"
    return RedirectResponse(f"/admin?import_msg={msg}", status_code=303)


@app.get("/admin/players/template.csv")
def admin_template_csv(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login")
    sample = "name,phone\nRavi Kumar,9876501234\n,9876501235\n"
    return StreamingResponse(
        iter([sample]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=players_template.csv"},
    )


@app.post("/admin/player/{pid}/update")
def admin_player_update(
    request: Request,
    pid: int,
    name: str = Form(...),
    phone: str = Form(...),
    password: str = Form(...),
    base_price: int = Form(...),
    batch_id: Optional[str] = Form(None),
    is_icon: Optional[str] = Form(None),
    icon_team_id: Optional[int] = Form(None),
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    phone = normalize_phone(phone)
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE players SET name = ?, phone = ?, password_plain_admin = ?,
                password_hash = ?, base_price = ?, batch_id = ?
            WHERE id = ?
            """,
            (name, phone, password, hash_password(password), base_price, batch_id or None, pid),
        )
        if is_icon == "on" and icon_team_id:
            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM players WHERE is_icon_player = 1 AND team_id = ? AND id != ?",
                (icon_team_id, pid),
            ).fetchone()["c"]
            if cnt == 0:
                conn.execute(
                    "UPDATE players SET is_icon_player = 0, status = 'pool', team_id = NULL WHERE is_icon_player = 1 AND team_id = ?",
                    (icon_team_id,),
                )
                conn.execute(
                    """
                    UPDATE players SET is_icon_player = 1, status = 'icon',
                        team_id = ?, batch_id = NULL WHERE id = ?
                    """,
                    (icon_team_id, pid),
                )
        elif is_icon != "on":
            p = conn.execute("SELECT status FROM players WHERE id = ?", (pid,)).fetchone()
            if p and p["status"] == "icon":
                conn.execute(
                    "UPDATE players SET is_icon_player = 0, status = 'pool', team_id = NULL WHERE id = ?",
                    (pid,),
                )
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/player/{pid}/delete")
def admin_player_delete(request: Request, pid: int):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        live = conn.execute(
            "SELECT current_player_id FROM auction_state WHERE id = 1"
        ).fetchone()
        if live and live["current_player_id"] == pid:
            return RedirectResponse("/admin?msg=Cannot+delete+player+on+block", status_code=303)
        conn.execute("DELETE FROM bids WHERE player_id = ?", (pid,))
        conn.execute("DELETE FROM players WHERE id = ?", (pid,))
    return RedirectResponse("/admin?msg=Player+removed", status_code=303)


@app.post("/admin/players/clear")
def admin_players_clear(request: Request, confirm_text: str = Form(...)):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    if confirm_text.strip().upper() != "CLEAR ALL":
        return RedirectResponse("/admin?msg=Type+CLEAR+ALL+to+confirm", status_code=303)
    with get_conn() as conn:
        conn.execute("DELETE FROM bids")
        conn.execute("DELETE FROM players")
        conn.execute(
            """
            UPDATE auction_state SET current_player_id = NULL, current_bid = 0,
                high_team_id = NULL, lot_ends_at = NULL, last_sale_json = NULL
            WHERE id = 1
            """
        )
    return RedirectResponse("/admin?msg=All+players+removed", status_code=303)


@app.post("/admin/team/{tid}/pin")
def admin_team_pin(request: Request, tid: int, captain_pin: str = Form(...)):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        conn.execute("UPDATE teams SET captain_pin = ? WHERE id = ?", (captain_pin.strip(), tid))
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/team/{tid}/display-name")
def admin_team_display_name(request: Request, tid: int, display_name: str = Form(...)):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    name = display_name.strip()[:80]
    if not name:
        return RedirectResponse("/admin?msg=Team+name+required", status_code=303)
    with get_conn() as conn:
        conn.execute("UPDATE teams SET display_name = ? WHERE id = ?", (name, tid))
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/team/{tid}/captain-name")
def admin_team_captain_name(request: Request, tid: int, captain_name: str = Form("")):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        conn.execute("UPDATE teams SET captain_name = ? WHERE id = ?", (captain_name.strip()[:80], tid))
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/team/{tid}/icon")
def admin_team_icon(request: Request, tid: int, player_id: str = Form("")):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    if not str(player_id).strip().isdigit():
        return RedirectResponse("/admin?msg=Pick+a+player+for+icon", status_code=303)
    pid = int(player_id)
    with get_conn() as conn:
        p = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
        if not p or p["is_icon_player"]:
            return RedirectResponse("/admin?msg=Bad+player+for+icon", status_code=303)
        if p["status"] not in ("pool", "unsold"):
            return RedirectResponse("/admin?msg=Player+must+be+pool+or+unsold", status_code=303)
        conn.execute(
            "UPDATE players SET is_icon_player = 0, status = 'pool', team_id = NULL "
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
    return RedirectResponse("/admin?msg=Icon+player+set", status_code=303)


@app.post("/admin/player/{pid}/assign-team")
def admin_player_assign_team(
    request: Request,
    pid: int,
    team_id: int = Form(...),
    sold_price: int = Form(...),
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    price = max(0, int(sold_price))
    with get_conn() as conn:
        live = conn.execute("SELECT current_player_id FROM auction_state WHERE id = 1").fetchone()
        if live and live["current_player_id"] == pid:
            return RedirectResponse("/admin?msg=Player+is+on+block", status_code=303)
        p = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
        if not p or p["is_icon_player"]:
            return RedirectResponse("/admin?msg=Cannot+assign", status_code=303)
        if p["status"] not in ("pool", "unsold"):
            return RedirectResponse("/admin?msg=Only+pool+or+unsold", status_code=303)
        team = conn.execute("SELECT * FROM teams WHERE id = ? AND is_active = 1", (team_id,)).fetchone()
        if not team:
            return RedirectResponse("/admin?msg=Team+not+found", status_code=303)
        if price > int(team["purse_remaining"]):
            return RedirectResponse("/admin?msg=Team+cannot+afford+price", status_code=303)
        conn.execute(
            """
            UPDATE players SET status = 'sold', team_id = ?, sold_price = ?
            WHERE id = ?
            """,
            (team_id, price, pid),
        )
        conn.execute(
            "UPDATE teams SET purse_remaining = purse_remaining - ? WHERE id = ?",
            (price, team_id),
        )
    return RedirectResponse("/admin?msg=Player+assigned+to+team", status_code=303)


@app.post("/admin/player/{pid}/correct-sale")
def admin_player_correct_sale(
    request: Request,
    pid: int,
    team_id: int = Form(...),
    sold_price: int = Form(...),
):
    """Fix team or price for an already-sold player. Stays sold — never back to unsold."""
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    new_price = max(0, int(sold_price))
    with get_conn() as conn:
        live = conn.execute("SELECT current_player_id FROM auction_state WHERE id = 1").fetchone()
        if live and live["current_player_id"] == pid:
            return RedirectResponse("/admin?msg=Player+is+on+block", status_code=303)
        p = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
        if not p or p["status"] != "sold" or p["is_icon_player"]:
            return RedirectResponse("/admin?msg=Only+sold+auction+players", status_code=303)
        old_tid = int(p["team_id"] or 0)
        old_price = int(p["sold_price"] or 0)
        new_tid = int(team_id)
        new_team = conn.execute(
            "SELECT * FROM teams WHERE id = ? AND is_active = 1", (new_tid,)
        ).fetchone()
        if not new_team:
            return RedirectResponse("/admin?msg=Team+not+found", status_code=303)
        if old_tid == new_tid:
            delta = new_price - old_price
            if delta > 0:
                if delta > int(new_team["purse_remaining"]):
                    return RedirectResponse("/admin?msg=Team+cannot+afford+new+price", status_code=303)
                conn.execute(
                    "UPDATE teams SET purse_remaining = purse_remaining - ? WHERE id = ?",
                    (delta, new_tid),
                )
            elif delta < 0:
                conn.execute(
                    "UPDATE teams SET purse_remaining = purse_remaining + ? WHERE id = ?",
                    (-delta, new_tid),
                )
        else:
            if old_tid:
                conn.execute(
                    "UPDATE teams SET purse_remaining = purse_remaining + ? WHERE id = ?",
                    (old_price, old_tid),
                )
            if new_price > int(new_team["purse_remaining"]):
                if old_tid:
                    conn.execute(
                        "UPDATE teams SET purse_remaining = purse_remaining - ? WHERE id = ?",
                        (old_price, old_tid),
                    )
                return RedirectResponse("/admin?msg=New+team+cannot+afford+price", status_code=303)
            conn.execute(
                "UPDATE teams SET purse_remaining = purse_remaining - ? WHERE id = ?",
                (new_price, new_tid),
            )
        conn.execute(
            "UPDATE players SET team_id = ?, sold_price = ? WHERE id = ?",
            (new_tid, new_price, pid),
        )
    return RedirectResponse("/admin?msg=Sale+corrected", status_code=303)


@app.post("/admin/announcement")
def admin_announcement(
    request: Request,
    title: str = Form(...),
    body: str = Form(...),
    pinned: Optional[str] = Form(None),
    show_on_live: Optional[str] = Form(None),
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO announcements (title, body, pinned, show_on_live, created_at)
            VALUES (?, ?, ?, ?, datetime('now'))
            """,
            (title, body, 1 if pinned == "on" else 0, 1 if show_on_live == "on" else 0),
        )
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/auction/start")
def admin_auction_start(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    auction_logic.start_auction()
    return _after_auction_action(
        request, "Auction is live — tap START NEXT PLAYER when ready"
    )


@app.post("/admin/auction/end")
def admin_auction_end(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    auction_logic.end_auction()
    return _after_auction_action(request, "Auction ended")


@app.post("/admin/auction/reset-mock")
def admin_auction_reset_mock(request: Request, confirm_text: str = Form(...)):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    if confirm_text.strip().upper() != "RESET MOCK":
        return RedirectResponse("/admin?msg=Type+RESET+MOCK+to+confirm", status_code=303)
    auction_logic.reset_mock_auction()
    return RedirectResponse("/admin?msg=Mock+auction+reset+-+teams+and+pool+ready", status_code=303)


@app.post("/admin/auction/pause")
def admin_auction_pause(request: Request, paused: int = Form(1)):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    auction_logic.set_pause(bool(paused))
    return _after_auction_action(
        request, "Timer paused" if paused else "Timer resumed"
    )


@app.post("/admin/auction/lot")
def admin_put_lot(request: Request, player_id: int = Form(...)):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    auction_logic.put_player_live(player_id)
    return _after_auction_action(request)


@app.post("/admin/auction/next")
def admin_auction_next(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    ok, note = auction_logic.call_next_in_pool()
    flag = "Lot opened" if ok else note
    return _after_auction_action(request, flag)


@app.post("/admin/auction/sell")
def admin_sell_now(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    auction_logic.sell_now()
    return _after_auction_action(request, "Sold")


@app.post("/admin/auction/sell-and-next")
def admin_sell_and_next(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    auction_logic.sell_now()
    ok, note = auction_logic.call_next_in_pool()
    flag = "Sold — next player on block" if ok else f"Sold. {note}"
    return _after_auction_action(request, flag[:120])


@app.get("/admin/export")
def admin_export(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login")
    output = io.StringIO()
    w = csv.writer(output)
    with get_conn() as conn:
        for r in conn.execute(
            "SELECT name, phone, password_plain_admin, base_price, status, batch_id, team_id, sold_price FROM players"
        ):
            w.writerow(r)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=auction_export.csv"},
    )


@app.api_route("/logout", methods=["GET", "POST"])
def logout(request: Request):
    return _logout_response(request)


@app.get("/admin/logout")
def admin_logout(request: Request):
    return _logout_response(request)


@app.post("/admin/logout")
def admin_logout_post(request: Request):
    return _logout_response(request)


@app.get("/captain/logout")
def captain_logout(request: Request):
    return _logout_response(request)


@app.post("/captain/logout")
def captain_logout_post(request: Request):
    return _logout_response(request)


@app.get("/player/logout")
def player_logout(request: Request):
    return _logout_response(request)


@app.post("/player/logout")
def player_logout_post(request: Request):
    return _logout_response(request)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8080, reload=True)