"""Organiser admin PIN (DB override + env default + recovery reset)."""

import secrets
import sqlite3
import unicodedata
from typing import Optional, Tuple

from app.config import ADMIN_PIN, ADMIN_PIN_RESET_CODE, ADMIN_RESET_USER

DEFAULT_MASTER_PASSWORD = "Lenovo@342#"


def _norm_cred(raw: str) -> str:
    return unicodedata.normalize("NFKC", (raw or "").strip())


def effective_admin_pin(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT admin_pin FROM event_settings WHERE id = 1").fetchone()
    stored = ""
    if row:
        try:
            stored = (row["admin_pin"] or "").strip()
        except (KeyError, IndexError, TypeError):
            stored = ""
    return stored if stored else (ADMIN_PIN or "").strip()


def verify_admin_pin(conn: sqlite3.Connection, pin: str) -> bool:
    supplied = (pin or "").strip()
    if not supplied:
        return False
    expected = effective_admin_pin(conn)
    if not expected:
        return False
    return secrets.compare_digest(supplied, expected)


def master_password_expected() -> str:
    return _norm_cred(ADMIN_PIN_RESET_CODE or DEFAULT_MASTER_PASSWORD)


def verify_organiser_master(username: str, password: str) -> bool:
    """Username admin + default master password (Lenovo@342#)."""
    user = _norm_cred(username).lower()
    expected_user = _norm_cred(ADMIN_RESET_USER or "admin").lower()
    if user != expected_user:
        return False
    supplied = _norm_cred(password)
    expected = master_password_expected()
    if not expected:
        return False
    return secrets.compare_digest(supplied, expected)


def verify_master_password_only(password: str) -> bool:
    """Master password without typing admin (Admin login PIN field)."""
    return verify_organiser_master(ADMIN_RESET_USER or "admin", password)


def is_organiser_username(raw: str) -> bool:
    return _norm_cred(raw).lower() == _norm_cred(ADMIN_RESET_USER or "admin").lower()


def verify_recovery_code(code: str) -> bool:
    return verify_organiser_master(ADMIN_RESET_USER or "admin", code)


def validate_new_pin(new_pin: str, confirm_pin: str) -> Tuple[bool, str]:
    a = (new_pin or "").strip()
    b = (confirm_pin or "").strip()
    if not a:
        return False, "Enter a new PIN"
    if len(a) < 4:
        return False, "PIN must be at least 4 characters"
    if len(a) > 32:
        return False, "PIN is too long (max 32)"
    if a != b:
        return False, "New PIN and confirm PIN do not match"
    if "\n" in a or "\r" in a:
        return False, "Invalid PIN"
    return True, ""


def set_admin_pin(conn: sqlite3.Connection, new_pin: str) -> None:
    pin = (new_pin or "").strip()
    conn.execute(
        """
        UPDATE event_settings SET admin_pin = ?, updated_at = datetime('now')
        WHERE id = 1
        """,
        (pin,),
    )


def admin_pin_is_custom(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT admin_pin FROM event_settings WHERE id = 1").fetchone()
    if not row:
        return False
    try:
        return bool((row["admin_pin"] or "").strip())
    except (KeyError, TypeError):
        return False