"""Application settings.

All configuration comes from environment variables, which are loaded from the
``.env`` file that sits next to ``app.py`` (or next to the .exe when packaged).
Nothing secret is hard-coded in the source code.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


def resource_dir() -> Path:
    """Folder that holds the bundled read-only files (frontend, templates...)."""
    if getattr(sys, "frozen", False):  # running as a PyInstaller .exe
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def user_dir() -> Path:
    """Folder for files the user edits or the app writes (.env, logs)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return resource_dir()


def load_env() -> None:
    """Load variables from .env (does nothing if python-dotenv or the file is missing)."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        return
    load_dotenv(user_dir() / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    db_backend: str      # "postgres" (real use) or "sqlite" (automated tests only)
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    db_schema: str       # optional PostgreSQL schema; empty = default (public)
    sqlite_path: str
    app_host: str
    app_port: int        # 0 = pick a free port automatically
    pbkdf2_iterations: int
    session_hours: int
    log_level: str


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def get_settings() -> Settings:
    """Read the settings from the environment (re-read on every call)."""
    env = os.environ.get
    return Settings(
        db_backend=env("GF_DB_BACKEND", "postgres").strip().lower(),
        db_host=env("DB_HOST", "localhost"),
        db_port=_int("DB_PORT", 5432),
        db_name=env("DB_NAME", "planning_db"),
        db_user=env("DB_USER", "postgres"),
        db_password=env("DB_PASSWORD", ""),
        db_schema=env("DB_SCHEMA", "").strip(),
        sqlite_path=env("GF_SQLITE_PATH", ""),
        app_host="127.0.0.1",  # the API is never exposed to the network
        app_port=_int("APP_PORT", 0),
        pbkdf2_iterations=_int("PBKDF2_ITERATIONS", 600_000),
        session_hours=_int("SESSION_HOURS", 8),
        log_level=env("LOG_LEVEL", "INFO").upper(),
    )
