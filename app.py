"""GARMENT FLOW - Production Planning System: the application launcher.

Run this file from PyCharm (right-click > Run 'app') or:   python app.py

What happens, in order:
  1. read the .env file          4. start the FastAPI backend (background thread)
  2. connect to PostgreSQL       5. open the desktop window and load the frontend
  3. create tables + demo data   6. on exit: stop the backend and close the database

Diagnostics without a window:    python app.py --check
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from backend.bootstrap import StartupError, setup_logging, start_backend, stop_backend
from backend.core.config import resource_dir

log = logging.getLogger("garmentflow")


def run_check() -> int:
    """Start and stop the backend without opening a window (for troubleshooting)."""
    try:
        db, server = start_backend()
    except StartupError as exc:
        print(f"\nSTART-UP FAILED\n{exc}\n", file=sys.stderr)
        return 2
    print(f"OK - database connected, tables ready, backend answering at {server.url}")
    stop_backend(db, server)
    return 0


def run_gui() -> int:
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication(sys.argv)
    app.setApplicationName("GARMENT FLOW")
    try:
        db, server = start_backend()
    except StartupError as exc:
        QMessageBox.critical(None, "GARMENT FLOW - cannot start",
                             f"{exc}\n\nFix the problem (see README.md > Troubleshooting) and start the app again.")
        return 2
    from desktop.window import MainWindow
    window = MainWindow(server.url, resource_dir() / "static" / "app_icon.png")
    app.aboutToQuit.connect(lambda: stop_backend(db, server))   # graceful shutdown
    window.show()
    return app.exec()


def main() -> int:
    parser = argparse.ArgumentParser(description="GARMENT FLOW - Production Planning System")
    parser.add_argument("--check", action="store_true", help="start the backend without a window and exit")
    args = parser.parse_args()
    setup_logging()
    try:
        return run_check() if args.check else run_gui()
    except Exception:  # noqa: BLE001
        log.exception("Fatal error")
        raise


if __name__ == "__main__":
    sys.exit(main())
