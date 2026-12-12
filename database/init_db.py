"""Create/upgrade the GARMENT FLOW tables and load demo data.

Run from the project root (PyCharm: right-click > Run, or in a terminal):

    python -m database.init_db               # create tables + demo data (first time only)
    python -m database.init_db --no-seed     # tables only
    python -m database.init_db --force-seed  # add any missing demo rows again

Safe to run many times: it only creates what is missing and never drops anything.
"""
from __future__ import annotations

import argparse
import logging
import sys

from backend.core.config import load_env
from backend.core.db import Database, DatabaseError
from database.migrations import migrate
from database.seed import seed_demo


def init_database(db: Database, seed: bool = True, force_seed: bool = False) -> dict:
    """Apply migrations, then (optionally) load demo data. Returns a small report."""
    applied = migrate(db)
    report: dict = {"migrations_applied": applied}
    if seed:
        with db.connection() as conn:
            report["seed"] = seed_demo(conn, force=force_seed)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Initialise the GARMENT FLOW database")
    parser.add_argument("--no-seed", action="store_true", help="create tables only")
    parser.add_argument("--force-seed", action="store_true", help="add missing demo rows even if demo data was loaded before")
    args = parser.parse_args(argv)
    load_env()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    db = Database()
    try:
        db.connect()
    except DatabaseError as exc:
        print(f"\nDATABASE ERROR\n{exc}\n", file=sys.stderr)
        return 2
    report = init_database(db, seed=not args.no_seed, force_seed=args.force_seed)
    db.close()
    print("Database ready.")
    print("  New migrations applied:", report["migrations_applied"] or "none (already up to date)")
    if "seed" in report:
        print("  Demo data:", report["seed"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
