import csv
import io
import secrets
from urllib.parse import quote_plus
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import auction_logic
from app.config import APP_BUILD_ID, DATA_DIR, LOCAL_DEV_PORT, LOW_MEMORY, SECRET_KEY, UPLOAD_DIR
from app.excel_import import import_players, parse_rows_from_upload
from app.audience import touch as audience_touch, watching_count
from app.exports import bids_xlsx, players_png, players_xlsx, team_squad_csv, team_squad_xlsx
from app.db import (
    get_conn,
    get_settings,
    hash_password,
    init_db,
    lot_seconds as lot_seconds_setting,
    normalize_phone,
    sync_num_teams,
    team_squad_summary,
    verify_password,
)
from app.live_snapshot import build_captain_snapshot, build_live_compact, build_live_snapshot
from app.purse import spent_on_sold_players, sync_all_active_purses, sync_team_purse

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


@app.exception_handler(StarletteHTTPException)
async def show_http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404:
        path = request.url.path
        hints = ""
        if path.startswith("/admin/seasons") or path.endswith("mark-completed"):
            hints = (
                "<p><strong>Old server?</strong> Stop every Python window, then run "
                "<code>start-fresh.bat</code> and open <a href='http://127.0.0.1:"
                f"{LOCAL_DEV_PORT}'>http://127.0.0.1:{LOCAL_DEV_PORT}</a>. Footer must show build "
                f"<strong>{APP_BUILD_ID}</strong>.</p>"
            )
        return HTMLResponse(
            f"<h1>Page not found</h1><p>Path: <code>{path}</code></p>{hints}"
            f"<p><a href='/'>Home</a> · <a href='/admin'>Admin</a> · "
            f"<a href='/admin/event#site-theme'>Themes</a></p>",
            status_code=404,
        )
    return HTMLResponse(str(exc.detail), status_code=exc.status_code)


@app.exception_handler(Exception)
async def show_server_error(request: Request, exc: Exception):
    if isinstance(exc, StarletteHTTPException):
        return await show_http_error(request, exc)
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
    from app.themes import normalize_theme

    return {
        "event_year": int(s.get("event_year") or 2027),
        "num_teams": int(s.get("num_teams") or 4),
        "site_theme": normalize_theme(s.get("site_theme") or "ocean"),
    }


templates.env.globals["branding"] = _branding
templates.env.globals["build_id"] = lambda: APP_BUILD_ID
templates.env.globals["local_dev_port"] = lambda: LOCAL_DEV_PORT


def _site_theme_choices():
    from app.themes import SITE_THEMES

    return SITE_THEMES


templates.env.globals["site_theme_choices"] = _site_theme_choices


@app.get("/api/build")
def api_build():
    return {
        "build": APP_BUILD_ID,
        "admin_teams": True,
        "team_bid_colors": True,
        "mark_completed": True,
        "site_themes": True,
    }

@app.on_event("startup")
def startup() -> None:
    init_db()
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    from app.bootstrap import ensure_default_roster

    ensure_default_roster()
    with get_conn() as conn:
        sync_all_active_purses(conn)
        conn.execute(
            """
            UPDATE auction_state SET paused = 0 WHERE id = 1
            AND EXISTS (SELECT 1 FROM event_settings WHERE id = 1 AND auction_status = 'ended')
            """
        )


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


def _admin_dest(return_to: str) -> str:
    key = return_to.strip().lower()
    return {
        "players": "/admin/players",
        "teams": "/admin/teams",
        "event": "/admin/event",
        "history": "/admin/history",
        "seasons": "/admin/seasons",
        "messages": "/admin/messages",
    }.get(key, "/admin")


def _admin_back(
    msg: Optional[str] = None,
    anchor: str = "",
    *,
    return_to: str = "",
    import_msg: Optional[str] = None,
) -> RedirectResponse:
    base = _admin_dest(return_to)
    url = base
    q: list[str] = []
    if msg:
        q.append("msg=" + quote_plus(msg[:120]))
    if import_msg:
        q.append("import_msg=" + quote_plus(import_msg[:200]))
    if q:
        url += "?" + "&".join(q)
    if anchor:
        url += f"#{anchor}"
    return RedirectResponse(url, status_code=303)


def _admin_players_context(conn, settings: Optional[dict] = None) -> dict:
    settings = settings or dict(get_settings(conn))
    teams = [dict(r) for r in conn.execute("SELECT * FROM teams ORDER BY id").fetchall()]
    players = [
        dict(r)
        for r in conn.execute(
            """
            SELECT * FROM players
            WHERE is_icon_player = 0 AND status NOT IN ('icon', 'captain')
            ORDER BY batch_order, name
            """
        ).fetchall()
    ]
    sold_players = [
        dict(r)
        for r in conn.execute(
            """
            SELECT p.*, t.display_name AS team_display_name
            FROM players p
            LEFT JOIN teams t ON t.id = p.team_id
            WHERE p.is_icon_player = 0 AND p.status = 'sold'
            ORDER BY t.id, p.name COLLATE NOCASE
            """
        ).fetchall()
    ]
    bids_by_player: dict = {}
    for row in conn.execute(
        """
        SELECT b.player_id, t.display_name AS team_name, b.amount, b.created_at
        FROM bids b
        JOIN teams t ON t.id = b.team_id
        ORDER BY b.id DESC
        """
    ):
        d = dict(row)
        bids_by_player.setdefault(d["player_id"], []).append(d)
    return {
        "settings": settings,
        "teams": teams,
        "sold_players": sold_players,
        "pool_players": [p for p in players if p["status"] == "pool"],
        "unsold_players": [p for p in players if p["status"] == "unsold"],
        "live_players": [p for p in players if p["status"] == "live"],
        "bids_by_player": bids_by_player,
        "player_counts": {
            "pool": sum(1 for p in players if p["status"] == "pool"),
            "unsold": sum(1 for p in players if p["status"] == "unsold"),
            "sold": len(sold_players),
        },
    }


def _after_auction_action(request: Request, msg: Optional[str] = None) -> RedirectResponse:
    referer = request.headers.get("referer") or ""
    if "/live" in referer:
        return _live_redirect(msg)
    return _admin_back(msg)


def _admin_pool_data(conn, settings: dict) -> dict:
    del settings
    pool = [
        dict(r)
        for r in conn.execute(
            """
            SELECT * FROM players
            WHERE status = 'pool' AND is_icon_player = 0
            ORDER BY batch_order, id
            """
        ).fetchall()
    ]
    pool_all = [
        dict(r)
        for r in conn.execute(
            """
            SELECT id, name, phone, status FROM players
            WHERE status IN ('pool', 'unsold') AND is_icon_player = 0
              AND status NOT IN ('icon', 'captain')
            ORDER BY CASE status WHEN 'pool' THEN 0 ELSE 1 END, batch_order, id
            """
        ).fetchall()
    ]
    unsold_list = [
        dict(r)
        for r in conn.execute(
            "SELECT id, name FROM players WHERE status = 'unsold' AND is_icon_player = 0 ORDER BY id DESC LIMIT 50"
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
def home(request: Request, msg: Optional[str] = None):
    with get_conn() as conn:
        settings = dict(get_settings(conn))
        roster = [
            dict(r)
            for r in conn.execute(
                """
                SELECT name, status FROM players
                WHERE is_icon_player = 0 AND status NOT IN ('icon', 'captain')
                ORDER BY name COLLATE NOCASE
                """
            ).fetchall()
        ]
        total = len(roster)
        sold = sum(1 for p in roster if p["status"] == "sold")
        pool_n = sum(1 for p in roster if p["status"] == "pool")
        unsold = sum(1 for p in roster if p["status"] == "unsold")
    flash = msg.replace("+", " ") if msg else None
    return templates.TemplateResponse(
        "home.html",
        {
            "request": request,
            "settings": settings,
            "roster": roster,
            "roster_stats": {
                "total": total,
                "sold": sold,
                "pool": pool_n,
                "unsold": unsold,
            },
            "flash_msg": flash,
        },
    )


def _organiser_reset_authed(request: Request) -> bool:
    return bool(request.session.get("organiser_pin_reset_auth"))


def _redirect_organiser_pin_reset(request: Request) -> RedirectResponse:
    request.session.clear()
    request.session["organiser_pin_reset_auth"] = True
    return RedirectResponse("/organiser/reset-pin", status_code=303)


@app.get("/organiser/reset-pin", response_class=HTMLResponse)
def organiser_reset_pin_page(request: Request):
    if not _organiser_reset_authed(request):
        return RedirectResponse("/player/login", status_code=303)
    return templates.TemplateResponse(
        "organiser_reset_pin.html",
        {"request": request, "pin_error": None, "flash_msg": None},
    )


@app.post("/organiser/reset-pin")
def organiser_reset_pin_post(
    request: Request,
    new_pin: str = Form(...),
    confirm_pin: str = Form(...),
):
    from app.admin_pin import set_admin_pin, validate_new_pin

    if not _organiser_reset_authed(request):
        return RedirectResponse("/player/login", status_code=303)
    ok, err = validate_new_pin(new_pin, confirm_pin)
    if not ok:
        return templates.TemplateResponse(
            "organiser_reset_pin.html",
            {"request": request, "pin_error": err, "flash_msg": None},
            status_code=400,
        )
    with get_conn() as conn:
        set_admin_pin(conn, new_pin.strip())
    request.session.clear()
    return RedirectResponse(
        "/admin/login?pin_msg="
        + quote_plus("Auction PIN updated. Log in with your new PIN."),
        status_code=303,
    )


@app.get("/organiser/logout")
@app.post("/organiser/logout")
def organiser_reset_logout(request: Request):
    request.session.pop("organiser_pin_reset_auth", None)
    return RedirectResponse("/player/login", status_code=303)


@app.get("/tracker", response_class=HTMLResponse)
def tracker_redirect(request: Request):
    with get_conn() as conn:
        year = int(get_settings(conn)["event_year"] or 2027)
    return RedirectResponse(f"/tracker/{year}", status_code=302)


@app.get("/tracker/{year}", response_class=HTMLResponse)
def tracker_year_page(request: Request, year: int):
    from app.archive import list_years, load_year

    with get_conn() as conn:
        years = list_years(conn)
        snap = load_year(conn, year)
    if not snap:
        return HTMLResponse(
            f"<h1>No data for {year}</h1><p><a href='/tracker'>Current season</a></p>",
            status_code=404,
        )
    return templates.TemplateResponse(
        "tracker.html",
        {"request": request, "year": year, "years": years, "snap": snap},
    )


@app.get("/api/tracker/{year}")
def api_tracker_year(year: int):
    from app.archive import load_year

    with get_conn() as conn:
        snap = load_year(conn, year)
    if not snap:
        return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse(snap)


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


def _viewer_id(request: Request) -> str:
    vid = request.session.get("viewer_id")
    if not vid:
        vid = secrets.token_hex(8)
        request.session["viewer_id"] = vid
    return str(vid)


@app.get("/api/live")
def api_live(request: Request):
    audience_touch(_viewer_id(request))
    snap = build_live_snapshot(include_admin=_admin_ok(request))
    snap["watching_count"] = watching_count()
    return JSONResponse(snap)


@app.get("/api/live/compact")
def api_live_compact(request: Request):
    audience_touch(_viewer_id(request))
    data = build_live_compact()
    data["watching_count"] = watching_count()
    return JSONResponse(data)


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
    if _organiser_reset_authed(request):
        return RedirectResponse("/organiser/reset-pin", status_code=302)
    redir = _redirect_if_logged_in(request)
    if redir:
        return redir
    return templates.TemplateResponse(
        "player_login.html",
        {"request": request, "error": None},
    )


@app.post("/player/reset-credentials")
def player_reset_credentials_post(
    request: Request,
    registered_name: str = Form(...),
    current_mobile: str = Form(...),
    current_password: str = Form(...),
    recovery_code: str = Form(...),
    new_mobile: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
):
    from app.player_credentials import reset_player_credentials

    with get_conn() as conn:
        ok, msg = reset_player_credentials(
            conn,
            registered_name=registered_name,
            current_mobile=current_mobile,
            current_password=current_password,
            recovery_code=recovery_code,
            new_mobile=new_mobile,
            new_password=new_password,
            confirm_password=confirm_password,
        )
    if not ok:
        q = "reset_msg=" + quote_plus(msg[:160])
    else:
        q = "reset_msg=" + quote_plus("✓ " + msg[:150])
    return RedirectResponse("/player/login?" + q, status_code=303)


@app.post("/player/login")
def player_login_post(request: Request, mobile: str = Form(...), password: str = Form("")):
    from app.admin_pin import is_organiser_username, verify_organiser_master

    if is_organiser_username(mobile):
        if verify_organiser_master(mobile, password):
            return _redirect_organiser_pin_reset(request)
        return templates.TemplateResponse(
            "player_login.html",
            {"request": request, "error": "Invalid organiser login"},
            status_code=401,
        )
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
def captain_team_update(request: Request, display_name: str = Form("")):
    """Team profile is admin-only; keep route so old bookmarks do not error."""
    del display_name
    tid = _captain_team(request)
    if not tid:
        return RedirectResponse("/captain/login", status_code=303)
    return RedirectResponse(
        "/captain?err=Team+name+and+captain+are+set+by+admin+only",
        status_code=303,
    )


@app.get("/captain/export")
def captain_export(request: Request):
    tid = _captain_team(request)
    if not tid:
        return RedirectResponse("/captain/login", status_code=303)
    with get_conn() as conn:
        team = conn.execute("SELECT display_name FROM teams WHERE id = ?", (tid,)).fetchone()
        slug = (team["display_name"] or "team").replace(" ", "_")[:40]
        try:
            data = team_squad_xlsx(conn, int(tid))
            return StreamingResponse(
                iter([data]),
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={
                    "Content-Disposition": f'attachment; filename="{slug}_squad.xlsx"',
                },
            )
        except Exception:
            csv_body = team_squad_csv(conn, int(tid))
            return Response(
                content="\ufeff" + csv_body,
                media_type="text/csv; charset=utf-8",
                headers={
                    "Content-Disposition": f'attachment; filename="{slug}_squad.csv"',
                },
            )


# --- Admin ---
@app.get("/admin/login", response_class=HTMLResponse)
def admin_login_get(request: Request, pin_msg: Optional[str] = None):
    if request.session.get("role") == "admin":
        return RedirectResponse("/admin", status_code=302)
    if request.session.get("role") in ("captain", "player"):
        return _redirect_if_logged_in(request)
    flash = pin_msg.replace("+", " ") if pin_msg else None
    return templates.TemplateResponse(
        "admin_login.html",
        {"request": request, "pin_error": None, "pin_reset_flash": flash},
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
    from app.admin_pin import verify_admin_pin, verify_master_password_only

    if verify_master_password_only(pin):
        return _redirect_organiser_pin_reset(request)
    with get_conn() as conn:
        if verify_admin_pin(conn, pin):
            return _admin_login_success(request)
    return templates.TemplateResponse(
        "admin_login.html",
        {"request": request, "pin_error": "Invalid admin PIN"},
        status_code=401,
    )


@app.post("/admin/login-pin")
def admin_login_pin_post(request: Request, pin: str = Form(...)):
    return admin_login_post(request, pin=pin)


def _player_counts(conn) -> dict:
    players = conn.execute(
        """
        SELECT status FROM players
        WHERE is_icon_player = 0 AND status NOT IN ('icon', 'captain')
        """
    ).fetchall()
    return {
        "pool": sum(1 for p in players if p["status"] == "pool"),
        "unsold": sum(1 for p in players if p["status"] == "unsold"),
        "sold": sum(1 for p in players if p["status"] == "sold"),
    }


def _team_page_context(conn) -> dict:
    settings = get_settings(conn)
    squad_max = int(settings["squad_max"] or 16)
    teams = [dict(r) for r in conn.execute("SELECT * FROM teams ORDER BY id").fetchall()]
    team_squads = {}
    for t in teams:
        if t.get("is_active"):
            t.update(team_squad_summary(conn, int(t["id"])))
            team_squads[t["id"]] = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT id, name, status, sold_price, is_icon_player, team_id
                    FROM players WHERE team_id = ?
                    ORDER BY is_icon_player DESC, sold_price DESC, name
                    """,
                    (t["id"],),
                ).fetchall()
            ]
    all_players = [
        dict(r)
        for r in conn.execute(
            """
            SELECT id, name, status, team_id, is_icon_player
            FROM players ORDER BY name COLLATE NOCASE
            """
        ).fetchall()
    ]
    return {
        "teams": teams,
        "team_squads": team_squads,
        "all_players": all_players,
        "squad_max": squad_max,
    }


@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(request: Request, import_msg: Optional[str] = None, msg: Optional[str] = None):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login")
    try:
        snap = build_live_snapshot(include_admin=True)
    except Exception:
        snap = {"current_player": None, "state": {"current_bid": 0, "paused": 0}}
    with get_conn() as conn:
        settings = dict(get_settings(conn))
        lot_sec = lot_seconds_setting(conn)
        state = dict(conn.execute("SELECT * FROM auction_state WHERE id = 1").fetchone())
        pool_ctx = _admin_pool_data(conn, settings)
        player_counts = _player_counts(conn)
    return templates.TemplateResponse(
        "admin.html",
        {
            "request": request,
            "settings": settings,
            "lot_seconds": lot_sec,
            "state": state,
            "pool": pool_ctx["pool"],
            "snap": snap,
            "import_msg": import_msg,
            "flash_msg": msg.replace("+", " ") if msg else None,
            "player_counts": player_counts,
            "admin_section": "home",
            "unsold_list": pool_ctx["unsold_list"],
            "next_in_pool": pool_ctx["next_in_pool"],
        },
    )


@app.get("/admin/teams", response_class=HTMLResponse)
def admin_teams_page(request: Request, msg: Optional[str] = None):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        settings = dict(get_settings(conn))
        ctx = _team_page_context(conn)
    return templates.TemplateResponse(
        "admin_teams.html",
        {
            "request": request,
            "settings": settings,
            "flash_msg": msg.replace("+", " ") if msg else None,
            "admin_section": "teams",
            **ctx,
        },
    )


@app.get("/admin/event", response_class=HTMLResponse)
def admin_event_page(request: Request, msg: Optional[str] = None):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        settings = dict(get_settings(conn))
    return templates.TemplateResponse(
        "admin_event.html",
        {
            "request": request,
            "settings": settings,
            "scheduled_input": _scheduled_for_input(settings.get("auction_scheduled_at")),
            "flash_msg": msg.replace("+", " ") if msg else None,
            "admin_section": "event",
        },
    )


@app.get("/admin/history", response_class=HTMLResponse)
def admin_history_page(
    request: Request,
    player_id: Optional[int] = None,
    msg: Optional[str] = None,
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        settings = dict(get_settings(conn))
        players_with_bids = [
            dict(r)
            for r in conn.execute(
                """
                SELECT DISTINCT p.id, p.name FROM bids b
                JOIN players p ON p.id = b.player_id
                ORDER BY p.name COLLATE NOCASE
                """
            ).fetchall()
        ]
        bid_log = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.id AS player_id, p.name AS player_name, t.display_name AS team_name,
                    t.id AS team_id, b.amount, b.created_at
                FROM bids b
                JOIN players p ON p.id = b.player_id
                JOIN teams t ON t.id = b.team_id
                ORDER BY b.id DESC
                LIMIT 200
                """
            ).fetchall()
        ]
        selected_player = None
        player_bids = []
        if player_id:
            row = conn.execute(
                "SELECT id, name FROM players WHERE id = ?", (player_id,)
            ).fetchone()
            if row:
                selected_player = dict(row)
                player_bids = [
                    dict(r)
                    for r in conn.execute(
                        """
                        SELECT t.display_name AS team_name, t.id AS team_id,
                            b.amount, b.created_at
                        FROM bids b
                        JOIN teams t ON t.id = b.team_id
                        WHERE b.player_id = ?
                        ORDER BY b.id
                        """,
                        (player_id,),
                    ).fetchall()
                ]
    return templates.TemplateResponse(
        "admin_history.html",
        {
            "request": request,
            "settings": settings,
            "players_with_bids": players_with_bids,
            "bid_log": bid_log,
            "selected_player_id": player_id,
            "selected_player": selected_player,
            "player_bids": player_bids,
            "flash_msg": msg.replace("+", " ") if msg else None,
            "admin_section": "history",
        },
    )


@app.get("/admin/seasons", response_class=HTMLResponse)
def admin_seasons_page(request: Request, msg: Optional[str] = None):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    from app.seasons import list_season_results

    with get_conn() as conn:
        settings = dict(get_settings(conn))
        seasons = list_season_results(conn)
    return templates.TemplateResponse(
        "admin_seasons.html",
        {
            "request": request,
            "settings": settings,
            "seasons": seasons,
            "flash_msg": msg.replace("+", " ") if msg else None,
            "admin_section": "seasons",
        },
    )


@app.post("/admin/seasons/save")
def admin_seasons_save(
    request: Request,
    year: int = Form(...),
    winner_name: str = Form(""),
    runner_up_name: str = Form(""),
    season_notes: str = Form(""),
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    from app.seasons import save_season_result

    with get_conn() as conn:
        save_season_result(conn, year, winner_name, runner_up_name, season_notes)
    return RedirectResponse("/admin/seasons?msg=Season+saved", status_code=303)


@app.post("/admin/seasons/delete")
def admin_seasons_delete(request: Request, year: int = Form(...)):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    from app.seasons import delete_season_result

    with get_conn() as conn:
        delete_season_result(conn, year)
    return RedirectResponse("/admin/seasons?msg=Season+row+removed", status_code=303)


@app.get("/admin/messages", response_class=HTMLResponse)
def admin_messages_page(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        settings = dict(get_settings(conn))
        posts = [dict(r) for r in conn.execute("SELECT * FROM announcements ORDER BY id DESC").fetchall()]
    return templates.TemplateResponse(
        "admin_messages.html",
        {
            "request": request,
            "settings": settings,
            "posts": posts,
            "admin_section": "messages",
        },
    )


@app.get("/admin/players", response_class=HTMLResponse)
def admin_players_page(
    request: Request,
    import_msg: Optional[str] = None,
    msg: Optional[str] = None,
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        ctx = _admin_players_context(conn)
    return templates.TemplateResponse(
        "admin_players.html",
        {
            "request": request,
            "import_msg": import_msg,
            "flash_msg": msg.replace("+", " ") if msg else None,
            "admin_section": "players",
            **ctx,
        },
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


@app.post("/admin/settings/theme")
def admin_settings_theme(request: Request, site_theme: str = Form("ocean")):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    from app.themes import normalize_theme

    theme = normalize_theme(site_theme)
    with get_conn() as conn:
        conn.execute(
            "UPDATE event_settings SET site_theme = ?, updated_at = datetime('now') WHERE id = 1",
            (theme,),
        )
    return RedirectResponse("/admin/event?msg=Theme+saved+for+everyone", status_code=303)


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
    home_welcome_message: str = Form(""),
    auction_ended_message: str = Form(""),
    tracker_info_text: str = Form(""),
    site_theme: str = Form("ocean"),
    return_to: str = Form(""),
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    from app.themes import normalize_theme

    theme = normalize_theme(site_theme)
    batch_val = None
    sched = auction_scheduled_at.strip() or None
    if sched and len(sched) == 16:
        sched = sched + ":00"
    new_year = max(2024, min(2100, int(event_year)))
    with get_conn() as conn:
        from app.archive import archive_season

        old_year = int(get_settings(conn)["event_year"] or 2027)
        if new_year != old_year:
            archive_season(conn)
        conn.execute(
            """
            UPDATE event_settings SET purse_per_team = ?, default_base_price = ?,
                min_bid_step = ?, squad_min = ?, squad_max = ?, squad_target = ?,
                auction_scheduled_at = ?, active_batch_id = ?,
                event_year = ?, live_headline = ?, live_subtitle = ?,
                home_welcome_message = ?, auction_ended_message = ?,
                tracker_info_text = ?, site_theme = ?,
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
                new_year,
                live_headline.strip()[:200],
                live_subtitle.strip()[:300],
                home_welcome_message.strip()[:4000],
                auction_ended_message.strip()[:4000],
                tracker_info_text.strip()[:8000],
                theme,
            ),
        )
        sync_num_teams(conn, num_teams)
        for t in conn.execute("SELECT id FROM teams WHERE is_active = 1").fetchall():
            conn.execute(
                "UPDATE teams SET purse_total = ? WHERE id = ?",
                (purse_per_team, t["id"]),
            )
        sync_all_active_purses(conn)
    if return_to.strip() == "live":
        dest = LIVE_HALL
    elif return_to.strip():
        dest = _admin_dest(return_to)
    else:
        dest = "/admin/event"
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
    if return_to.strip() == "live":
        return _live_redirect("Player added")
    return _admin_back("Player added", return_to=return_to)


@app.post("/admin/players/import")
async def admin_players_import(
    request: Request,
    file: UploadFile = File(...),
    batch_id: str = Form(""),
    return_to: str = Form(""),
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    content = await file.read()
    try:
        rows = parse_rows_from_upload(file.filename or "upload.xlsx", content)
    except ValueError as e:
        return _admin_back(import_msg=str(e)[:80], return_to=return_to)
    b_id = int(batch_id) if batch_id.strip().isdigit() else None
    with get_conn() as conn:
        added, skipped, errs = import_players(conn, rows, b_id)
    msg = f"Imported {added}, skipped duplicates {skipped}"
    if errs:
        msg += f" ({len(errs)} warnings)"
    return _admin_back(import_msg=msg, return_to=return_to)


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
    return_to: str = Form(""),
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
    return _admin_back(return_to=return_to)


@app.post("/admin/player/{pid}/delete")
def admin_player_delete(request: Request, pid: int, return_to: str = Form("")):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        live = conn.execute(
            "SELECT current_player_id FROM auction_state WHERE id = 1"
        ).fetchone()
        if live and live["current_player_id"] == pid:
            return RedirectResponse("/admin?msg=Cannot+delete+player+on+block", status_code=303)
        prow = conn.execute(
            "SELECT team_id FROM players WHERE id = ?", (pid,)
        ).fetchone()
        tid = int(prow["team_id"] or 0) if prow and prow["team_id"] else 0
        conn.execute("DELETE FROM bids WHERE player_id = ?", (pid,))
        conn.execute("DELETE FROM players WHERE id = ?", (pid,))
        if tid:
            sync_team_purse(conn, tid)
    return _admin_back("Player removed", return_to=return_to)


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
        sync_all_active_purses(conn)
    return RedirectResponse("/admin?msg=All+players+removed", status_code=303)


@app.post("/admin/team/{tid}/pin")
def admin_team_pin(request: Request, tid: int, captain_pin: str = Form(...)):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        conn.execute("UPDATE teams SET captain_pin = ? WHERE id = ?", (captain_pin.strip(), tid))
    return _admin_back(anchor=f"team-{tid}")


@app.post("/admin/team/{tid}/display-name")
def admin_team_display_name(request: Request, tid: int, display_name: str = Form(...)):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    name = display_name.strip()[:80]
    if not name:
        return _admin_back("Team name required")
    with get_conn() as conn:
        conn.execute("UPDATE teams SET display_name = ? WHERE id = ?", (name, tid))
    return _admin_back(anchor=f"team-{tid}")


@app.post("/admin/team/{tid}/captain-name")
def admin_team_captain_name(request: Request, tid: int, captain_name: str = Form("")):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    with get_conn() as conn:
        conn.execute("UPDATE teams SET captain_name = ? WHERE id = ?", (captain_name.strip()[:80], tid))
    return _admin_back(anchor=f"team-{tid}")


@app.post("/admin/team/{tid}/save")
def admin_team_save(
    request: Request,
    tid: int,
    display_name: str = Form(...),
    captain_player_id: str = Form(""),
    icon_player_id: str = Form(""),
    captain_pin: str = Form(""),
    return_to: str = Form("teams"),
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    from app.team_admin import save_team_bundle

    icon_id: Optional[int] = None
    if icon_player_id.strip().isdigit():
        icon_id = int(icon_player_id)
    try:
        with get_conn() as conn:
            kwargs: dict = {
                "display_name": display_name,
                "captain_pin": captain_pin,
            }
            if captain_player_id.strip() == "":
                kwargs["clear_captain"] = True
            elif captain_player_id.strip().isdigit():
                kwargs["captain_player_id"] = int(captain_player_id)
            if icon_id:
                kwargs["icon_player_id"] = icon_id
            save_team_bundle(conn, tid, **kwargs)
    except ValueError as e:
        return _admin_back(str(e)[:80], anchor=f"team-{tid}", return_to=return_to)
    return _admin_back("Team saved", anchor=f"team-{tid}", return_to=return_to)


@app.post("/admin/team/{tid}/icon")
def admin_team_icon(request: Request, tid: int, player_id: str = Form("")):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    if not str(player_id).strip().isdigit():
        return RedirectResponse("/admin/teams?msg=Pick+a+player+for+icon", status_code=303)
    from app.team_admin import apply_icon_player

    try:
        with get_conn() as conn:
            apply_icon_player(conn, tid, int(player_id))
    except ValueError:
        return RedirectResponse("/admin/teams?msg=Bad+icon+player", status_code=303)
    return _admin_back("Icon player saved", anchor=f"team-{tid}", return_to="teams")


@app.post("/admin/player/{pid}/assign-team")
def admin_player_assign_team(
    request: Request,
    pid: int,
    team_id: int = Form(...),
    sold_price: int = Form(...),
    return_to: str = Form(""),
):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    price = max(0, int(sold_price))
    with get_conn() as conn:
        live = conn.execute("SELECT current_player_id FROM auction_state WHERE id = 1").fetchone()
        if live and live["current_player_id"] == pid:
            return _admin_back("Player is on block", return_to=return_to)
        p = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
        if not p or p["is_icon_player"]:
            return _admin_back("Cannot assign", return_to=return_to)
        if p["status"] not in ("pool", "unsold"):
            return _admin_back("Only pool or unsold", return_to=return_to)
        team = conn.execute("SELECT * FROM teams WHERE id = ? AND is_active = 1", (team_id,)).fetchone()
        if not team:
            return _admin_back("Team not found", return_to=return_to)
        spent = spent_on_sold_players(conn, int(team_id))
        if spent + price > int(team["purse_total"]):
            return _admin_back("Team cannot afford price", return_to=return_to)
        conn.execute(
            """
            UPDATE players SET status = 'sold', team_id = ?, sold_price = ?
            WHERE id = ?
            """,
            (team_id, price, pid),
        )
        sync_team_purse(conn, int(team_id))
    return _admin_back("Player assigned to team", anchor="sold-players", return_to=return_to)


@app.post("/admin/player/{pid}/correct-sale")
def admin_player_correct_sale(
    request: Request,
    pid: int,
    team_id: int = Form(...),
    sold_price: int = Form(...),
    return_team: str = Form(""),
    return_to: str = Form(""),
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

        def _spent_excluding(team_id: int) -> int:
            s = spent_on_sold_players(conn, team_id)
            if int(p["team_id"] or 0) == team_id:
                s -= old_price
            return s

        if _spent_excluding(new_tid) + new_price > int(new_team["purse_total"]):
            return RedirectResponse("/admin?msg=Team+cannot+afford+price", status_code=303)
        conn.execute(
            "UPDATE players SET team_id = ?, sold_price = ? WHERE id = ?",
            (new_tid, new_price, pid),
        )
        if old_tid:
            sync_team_purse(conn, old_tid)
        if new_tid:
            sync_team_purse(conn, new_tid)
    if return_to.strip().lower() == "players":
        anchor = "sold-players"
    elif return_team.strip().isdigit():
        anchor = f"team-{return_team.strip()}"
    else:
        anchor = "sold-players"
    return _admin_back("Sale corrected", anchor=anchor, return_to=return_to)


@app.post("/admin/player/{pid}/return-to-auction")
def admin_player_return_to_auction(
    request: Request,
    pid: int,
    target: str = Form("unsold"),
    return_team: str = Form(""),
    return_to: str = Form(""),
):
    """Remove sold player from team and put back in pool or unsold list (purse refunded)."""
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    dest = "pool" if target.strip().lower() == "pool" else "unsold"
    with get_conn() as conn:
        live = conn.execute("SELECT current_player_id FROM auction_state WHERE id = 1").fetchone()
        if live and live["current_player_id"] == pid:
            return RedirectResponse("/admin?msg=Player+is+on+block", status_code=303)
        p = conn.execute("SELECT * FROM players WHERE id = ?", (pid,)).fetchone()
        if not p or p["is_icon_player"]:
            return RedirectResponse("/admin?msg=Cannot+return+icon", status_code=303)
        if p["status"] != "sold":
            return RedirectResponse("/admin?msg=Only+sold+players", status_code=303)
        old_tid = int(p["team_id"] or 0)
        conn.execute(
            """
            UPDATE players SET status = ?, team_id = NULL, sold_price = NULL
            WHERE id = ?
            """,
            (dest, pid),
        )
        if old_tid:
            sync_team_purse(conn, old_tid)
    label = "pool" if dest == "pool" else "unsold list"
    if return_to.strip().lower() == "players":
        anchor = "auction-unsold"
    elif return_team.strip().isdigit():
        anchor = f"team-{return_team.strip()}"
    else:
        anchor = "auction-unsold"
    return _admin_back(f"Player back on {label}", anchor=anchor, return_to=return_to)


@app.post("/admin/save-season-snapshot")
def admin_save_season_snapshot(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    from app.archive import archive_season

    with get_conn() as conn:
        y = archive_season(conn)
    return RedirectResponse(f"/tracker/{y}?msg=snapshot+saved", status_code=303)


@app.post("/admin/post-ended-message")
def admin_post_ended_message(
    request: Request,
    auction_ended_message: str = Form(...),
    title: str = Form("Auction finished"),
):
    """Save ended message and publish it on the home page for everyone."""
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    msg = auction_ended_message.strip()[:4000]
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE event_settings SET auction_ended_message = ?,
                auction_status = 'ended', updated_at = datetime('now') WHERE id = 1
            """,
            (msg,),
        )
    return RedirectResponse("/admin?msg=Ended+message+posted+for+everyone", status_code=303)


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
            (title, body, 1, 1),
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
    auction_logic.end_auction(archive=False)
    return _after_auction_action(
        request,
        "Bidding stopped (current player settled). Freeze season in Admin when fully done.",
    )


@app.post("/admin/auction/mark-completed")
def admin_auction_mark_completed(request: Request):
    """Save season snapshot, end auction, then admin sets winner/runner-up."""
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    try:
        year = auction_logic.freeze_and_close_season()
    except Exception as exc:
        _log_exception(exc)
        return RedirectResponse(
            "/admin?msg=Could+not+freeze+season+-+see+data%2Flast_error.log",
            status_code=303,
        )
    return RedirectResponse(
        f"/admin/seasons?msg=Season+{year}+frozen+and+saved+to+history.+Set+winner+and+runner-up.",
        status_code=303,
    )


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
def admin_export_players_xlsx(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login")
    with get_conn() as conn:
        data = players_xlsx(conn)
    return StreamingResponse(
        iter([data]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="ypl_players.xlsx"'},
    )


@app.get("/admin/export/players.png")
def admin_export_players_png(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login")
    if LOW_MEMORY:
        return RedirectResponse(
            "/admin/event?msg=PNG+export+disabled+on+512MB+host+—+use+Excel",
            status_code=303,
        )
    try:
        with get_conn() as conn:
            data = players_png(conn)
    except RuntimeError:
        return RedirectResponse("/admin?msg=PNG+export+unavailable", status_code=303)
    return StreamingResponse(
        iter([data]),
        media_type="image/png",
        headers={"Content-Disposition": 'attachment; filename="ypl_players.png"'},
    )


@app.get("/admin/export/bids")
def admin_export_bids_xlsx(request: Request):
    if not _admin_ok(request):
        return RedirectResponse("/admin/login")
    with get_conn() as conn:
        data = bids_xlsx(conn)
    return StreamingResponse(
        iter([data]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="ypl_bids.xlsx"'},
    )


@app.get("/admin/export/handoff-zip")
def admin_export_handoff_zip(request: Request):
    """Code + season JSON for a friend to push to GitHub (no .venv / no .db)."""
    if not _admin_ok(request):
        return RedirectResponse("/admin/login", status_code=303)
    from app.handoff_zip import build_handoff_zip

    with get_conn() as conn:
        year = int(get_settings(conn)["event_year"] or 2027)
    data = build_handoff_zip(year)
    fname = f"ypl_handoff_{year}.zip"
    return StreamingResponse(
        iter([data]),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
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