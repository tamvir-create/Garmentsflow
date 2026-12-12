"""Password hashing and session-token helpers (standard library only)."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets

from backend.core.config import get_settings


def hash_password(password: str, iterations: int | None = None) -> str:
    """PBKDF2-HMAC-SHA256 with a random salt. Format: pbkdf2_sha256$iters$salt$hash."""
    iterations = iterations or get_settings().pbkdf2_iterations
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iters, salt_hex, hash_hex = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


def password_problem(password: str) -> str | None:
    """Return a message if the password is too weak, otherwise None."""
    if len(password or "") < 8:
        return "Password must be at least 8 characters long."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain at least one letter and one number."
    if len(password) > 128:
        return "Password is too long (maximum 128 characters)."
    return None


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Only the SHA-256 of a session token is stored in the database."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
