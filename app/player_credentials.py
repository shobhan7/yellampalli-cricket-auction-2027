"""Player login reset (name + current password + recovery code)."""

import secrets
import sqlite3
from typing import Tuple

from app.config import ADMIN_PIN_RESET_CODE
from app.db import hash_password, normalize_phone, verify_password


def _name_key(name: str) -> str:
    return " ".join((name or "").strip().lower().split())


def verify_recovery_code(code: str) -> bool:
    supplied = (code or "").strip()
    expected = (ADMIN_PIN_RESET_CODE or "").strip()
    if not expected:
        return False
    return secrets.compare_digest(supplied, expected)


def player_uses_mobile_as_password(row: sqlite3.Row) -> bool:
    """Default login: mobile only, password same as phone — no self-reset."""
    phone = (row["phone"] or "").strip()
    plain = (row["password_plain_admin"] or "").strip()
    if plain and plain != phone:
        return False
    try:
        return verify_password(phone, row["password_hash"])
    except (TypeError, ValueError):
        return False


def player_can_self_reset(row: sqlite3.Row) -> bool:
    return not player_uses_mobile_as_password(row)


def reset_player_credentials(
    conn: sqlite3.Connection,
    *,
    registered_name: str,
    current_mobile: str,
    current_password: str,
    recovery_code: str,
    new_mobile: str,
    new_password: str,
    confirm_password: str,
) -> Tuple[bool, str]:
    if not verify_recovery_code(recovery_code):
        return False, "Wrong recovery code"

    phone = normalize_phone(current_mobile)
    if not phone:
        return False, "Enter your registered mobile number"

    row = conn.execute("SELECT * FROM players WHERE phone = ?", (phone,)).fetchone()
    if not row:
        return False, "Mobile not registered"

    if _name_key(registered_name) != _name_key(row["name"] or ""):
        return False, "Name does not match our records for this mobile"

    if player_uses_mobile_as_password(row):
        return False, (
            "You only use mobile-as-password. Ask the organiser to reset your login in Admin."
        )

    cur_pwd = (current_password or "").strip()
    if not cur_pwd or not verify_password(cur_pwd, row["password_hash"]):
        return False, "Current password does not match"

    new_phone = normalize_phone(new_mobile)
    if len(new_phone) < 10:
        return False, "Enter a valid new mobile number"

    np = (new_password or "").strip()
    cp = (confirm_password or "").strip()
    if len(np) < 4:
        return False, "New password must be at least 4 characters"
    if np != cp:
        return False, "New password and confirm do not match"

    if new_phone != phone:
        clash = conn.execute(
            "SELECT id FROM players WHERE phone = ? AND id != ?",
            (new_phone, row["id"]),
        ).fetchone()
        if clash:
            return False, "That new mobile is already registered to another player"

    conn.execute(
        """
        UPDATE players SET phone = ?, password_hash = ?, password_plain_admin = ?
        WHERE id = ?
        """,
        (new_phone, hash_password(np), np, row["id"]),
    )
    return True, "Login updated. Use your new mobile and new password."