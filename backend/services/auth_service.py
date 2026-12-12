"""Authentication, sessions and user management.

* Passwords: PBKDF2-HMAC-SHA256 with a random salt (never stored in plain text).
* Sessions: random token in an HttpOnly + SameSite=Strict cookie; only the SHA-256 of the
  token is stored in the database, sessions expire and slide while the user is active.
* Brute-force protection: 5 wrong passwords lock the account for 5 minutes.
"""
from __future__ import annotations

import re
from datetime import timedelta

from backend.core import dates, security
from backend.core.db import Conn
from backend.core.errors import Conflict, NotFound, Unauthorized, ValidationError
from backend.core.config import get_settings
from backend.services.audit import log_action
from backend.services.settings import get_setting

COOKIE_NAME = "gf_session"
MAX_FAILED = 5
LOCK_MINUTES = 5
ROLES = ("admin", "planner", "viewer")
_DUMMY_HASH = None


def public_user(u: dict) -> dict:
    return {"id": u["id"], "username": u["username"], "full_name": u["full_name"], "email": u.get("email"),
            "role": u["role"], "is_active": bool(u["is_active"]), "must_change_password": bool(u["must_change_password"]),
            "last_login": u.get("last_login")}


def _session_hours(conn: Conn) -> int:
    try:
        return max(1, int(get_setting(conn, "session_hours")))
    except ValueError:
        return get_settings().session_hours


# ------------------------------------------------------------------ login / session
def login(conn: Conn, username: str, password: str) -> tuple[str, dict, int]:
    """Returns (session_token, user, max_age_seconds) or raises Unauthorized."""
    global _DUMMY_HASH
    now = dates.utcnow()
    user = conn.one("SELECT * FROM gf_users WHERE LOWER(username) = %s", [(username or "").strip().lower()])
    if user and user["locked_until"] and dates.utcnow() < user["locked_until"]:
        minutes = int((user["locked_until"] - now).total_seconds() // 60) + 1
        raise Unauthorized(f"Too many failed attempts. This account is locked for about {minutes} more minute(s).")
    if user is None:  # keep timing similar for unknown users
        _DUMMY_HASH = _DUMMY_HASH or security.hash_password("dummy-Password-1")
        security.verify_password(password or "", _DUMMY_HASH)
        ok = False
    else:
        ok = security.verify_password(password or "", user["password_hash"])
    if not ok:
        if user:
            attempts = user["failed_attempts"] + 1
            locked = now + timedelta(minutes=LOCK_MINUTES) if attempts >= MAX_FAILED else None
            conn.update("gf_users", user["id"], {"failed_attempts": 0 if locked else attempts, "locked_until": locked})
            log_action(conn, None, "login_failed", "user", user["id"], user["username"])
        conn.commit()  # keep the failure counter even though we raise below
        raise Unauthorized("Invalid username or password.")
    if not user["is_active"]:
        raise Unauthorized("This account is disabled. Please contact an administrator.")
    hours = _session_hours(conn)
    token = security.new_session_token()
    conn.execute("DELETE FROM gf_sessions WHERE expires_at < %s", [now])
    conn.insert("gf_sessions", {"token_hash": security.hash_token(token), "user_id": user["id"], "created_at": now,
                                "expires_at": now + timedelta(hours=hours), "last_seen": now})
    conn.update("gf_users", user["id"], {"failed_attempts": 0, "locked_until": None, "last_login": now})
    log_action(conn, user, "login", "user", user["id"])
    return token, public_user(user), hours * 3600


def user_from_token(conn: Conn, token: str | None) -> dict | None:
    if not token:
        return None
    now = dates.utcnow()
    row = conn.one("SELECT s.id AS session_id, s.expires_at, s.last_seen, u.* FROM gf_sessions s "
                   "JOIN gf_users u ON u.id = s.user_id WHERE s.token_hash = %s", [security.hash_token(token)])
    if not row or row["expires_at"] < now or not row["is_active"]:
        return None
    if (now - row["last_seen"]).total_seconds() > 60:  # sliding expiry, at most once a minute
        conn.update("gf_sessions", row["session_id"], {"last_seen": now, "expires_at": now + timedelta(hours=_session_hours(conn))})
    row["token_hash"] = security.hash_token(token)
    return row


def logout(conn: Conn, token: str | None) -> None:
    if token:
        conn.execute("DELETE FROM gf_sessions WHERE token_hash = %s", [security.hash_token(token)])


def change_password(conn: Conn, user: dict, current: str, new: str) -> None:
    if not security.verify_password(current or "", user["password_hash"]):
        raise ValidationError({"current_password": "The current password is incorrect."})
    problem = security.password_problem(new or "")
    if problem:
        raise ValidationError({"new_password": problem})
    if new == current:
        raise ValidationError({"new_password": "The new password must be different from the current one."})
    conn.update("gf_users", user["id"], {"password_hash": security.hash_password(new), "must_change_password": False,
                                         "failed_attempts": 0, "locked_until": None})
    conn.execute("DELETE FROM gf_sessions WHERE user_id = %s AND token_hash <> %s", [user["id"], user["token_hash"]])
    log_action(conn, user, "password_change", "user", user["id"])


# ------------------------------------------------------------------ user management (admin)
def list_users(conn: Conn) -> list[dict]:
    rows = conn.query("SELECT * FROM gf_users ORDER BY username")
    return [public_user(r) for r in rows]


def _validate_user(conn: Conn, data: dict, existing: dict | None) -> dict:
    errors: dict[str, str] = {}
    out: dict = {}
    if existing is None:
        username = str(data.get("username") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,50}", username):
            errors["username"] = "Username must be 3-50 characters (letters, digits, . _ -)."
        elif conn.one("SELECT id FROM gf_users WHERE LOWER(username) = %s", [username.lower()]):
            errors["username"] = f"Username '{username}' already exists."
        out["username"] = username
    full_name = str(data.get("full_name") or "").strip()
    if not full_name or len(full_name) > 120:
        errors["full_name"] = "Full name is required (maximum 120 characters)."
    out["full_name"] = full_name
    email = str(data.get("email") or "").strip()
    if email and (len(email) > 150 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)):
        errors["email"] = "Enter a valid email address."
    out["email"] = email or None
    role = data.get("role")
    if role not in ROLES:
        errors["role"] = "Role must be admin, planner or viewer."
    out["role"] = role
    out["is_active"] = bool(data.get("is_active", True))
    if errors:
        raise ValidationError(errors)
    return out


def _other_active_admins(conn: Conn, user_id: int) -> int:
    return conn.scalar("SELECT COUNT(*) FROM gf_users WHERE role = 'admin' AND is_active = %s AND id <> %s", [True, user_id], 0)


def create_user(conn: Conn, data: dict, actor: dict) -> dict:
    clean = _validate_user(conn, data, None)
    password = str(data.get("password") or "")
    problem = security.password_problem(password)
    if problem:
        raise ValidationError({"password": problem})
    uid = conn.insert("gf_users", {**clean, "password_hash": security.hash_password(password), "must_change_password": True,
                                   "failed_attempts": 0, "created_at": dates.utcnow()})
    log_action(conn, actor, "create", "user", uid, clean["username"])
    return public_user(conn.one("SELECT * FROM gf_users WHERE id = %s", [uid]))


def update_user(conn: Conn, user_id: int, data: dict, actor: dict) -> dict:
    existing = conn.one("SELECT * FROM gf_users WHERE id = %s", [user_id])
    if not existing:
        raise NotFound("User not found.")
    clean = _validate_user(conn, data, existing)
    if user_id == actor["id"] and (clean["role"] != "admin" or not clean["is_active"]):
        raise Conflict("You cannot remove your own admin access or deactivate your own account.")
    if existing["role"] == "admin" and (clean["role"] != "admin" or not clean["is_active"]) and not _other_active_admins(conn, user_id):
        raise Conflict("At least one active administrator must remain.")
    conn.update("gf_users", user_id, clean)
    if not clean["is_active"]:
        conn.execute("DELETE FROM gf_sessions WHERE user_id = %s", [user_id])
    log_action(conn, actor, "update", "user", user_id, existing["username"])
    return public_user(conn.one("SELECT * FROM gf_users WHERE id = %s", [user_id]))


def reset_password(conn: Conn, user_id: int, new_password: str, actor: dict) -> None:
    target = conn.one("SELECT * FROM gf_users WHERE id = %s", [user_id])
    if not target:
        raise NotFound("User not found.")
    problem = security.password_problem(new_password or "")
    if problem:
        raise ValidationError({"password": problem})
    conn.update("gf_users", user_id, {"password_hash": security.hash_password(new_password), "must_change_password": True,
                                      "failed_attempts": 0, "locked_until": None})
    conn.execute("DELETE FROM gf_sessions WHERE user_id = %s", [user_id])
    log_action(conn, actor, "reset_password", "user", user_id, target["username"])


def delete_user(conn: Conn, user_id: int, actor: dict) -> None:
    target = conn.one("SELECT * FROM gf_users WHERE id = %s", [user_id])
    if not target:
        raise NotFound("User not found.")
    if user_id == actor["id"]:
        raise Conflict("You cannot delete your own account.")
    if target["role"] == "admin" and target["is_active"] and not _other_active_admins(conn, user_id):
        raise Conflict("At least one active administrator must remain.")
    conn.delete("gf_users", user_id)
    log_action(conn, actor, "delete", "user", user_id, target["username"])
