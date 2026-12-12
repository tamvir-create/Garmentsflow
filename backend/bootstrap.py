"""Start-up sequence shared by app.py (GUI) and ``app.py --check`` (no window)."""
from __future__ import annotations

import json
import logging
import logging.handlers
import urllib.request

from backend.core.config import get_settings, load_env, user_dir
from backend.core.db import Database, DatabaseError
from backend.server import BackgroundServer

log = logging.getLogger("garmentflow")


class StartupError(Exception):
    """Something prevented the app from starting; the message is shown to the user."""


def setup_logging() -> None:
    load_env()
    folder = user_dir() / "logs"
    folder.mkdir(exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(folder / "garment_flow.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(get_settings().log_level)
    root.addHandler(handler)


def start_backend() -> tuple[Database, BackgroundServer]:
    """Connect to PostgreSQL -> create/upgrade tables -> start the API server -> verify it answers."""
    from database.init_db import init_database
    settings = get_settings()
    db = Database(settings)
    try:
        db.connect()
    except DatabaseError as exc:
        raise StartupError(f"Cannot connect to the database.\n\n{exc}") from exc
    try:
        report = init_database(db)
        log.info("Database ready: %s", report)
    except Exception as exc:  # noqa: BLE001
        log.exception("Database initialisation failed")
        db.close()
        raise StartupError(f"The database tables could not be prepared.\n\n{exc}") from exc
    try:
        from backend.main import create_app
        server = BackgroundServer(create_app(db), settings.app_host, settings.app_port)
        server.start()
    except Exception as exc:  # noqa: BLE001
        log.exception("Backend failed to start")
        db.close()
        raise StartupError(f"The backend could not be started.\n\n{exc}") from exc
    try:
        with urllib.request.urlopen(f"{server.url}/api/health", timeout=10) as response:
            if json.loads(response.read()).get("status") != "ok":
                raise RuntimeError("health check failed")
    except Exception as exc:  # noqa: BLE001
        server.stop()
        db.close()
        raise StartupError(f"The backend started but does not answer requests.\n\n{exc}") from exc
    log.info("Backend running at %s", server.url)
    return db, server


def stop_backend(db: Database | None, server: BackgroundServer | None) -> None:
    """Graceful shutdown: stop accepting requests, then close database connections."""
    if server:
        server.stop()
    if db:
        db.close()
    log.info("Backend stopped")
