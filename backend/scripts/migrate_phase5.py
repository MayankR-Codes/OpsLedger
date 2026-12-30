"""Add approval scope without resetting existing PostgreSQL records.

Run explicitly on an existing initialized main DB. Fresh init_db already
creates this column from the ORM; repeating this migration is safe.
"""

import argparse

from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from app.db import get_engine


def main() -> int:
    parser = argparse.ArgumentParser(description="Check or install the Phase 5 approval scope column.")
    parser.add_argument("--check", action="store_true", help="Inspect schema only; do not modify PostgreSQL.")
    args = parser.parse_args()
    try:
        if args.check:
            with get_engine().connect() as connection:
                inspector = inspect(connection)
                if not inspector.has_table("approvals"):
                    print("Missing approvals table. Check database configuration and initialization.")
                    return 1
                installed = any(column["name"] == "scope" for column in inspector.get_columns("approvals"))
                print("Phase 5 approval scope column ready." if installed else "Phase 5 scope column missing. Run python -m scripts.migrate_phase5")
                return 0 if installed else 1
        with get_engine().begin() as connection:
            connection.execute(text("ALTER TABLE approvals ADD COLUMN IF NOT EXISTS scope JSONB"))
        print("Phase 5 approval scope column ready (existing records preserved).")
        return 0
    except (SQLAlchemyError, ValueError, ImportError) as exc:
        print(f"Phase 5 migration failed ({type(exc).__name__}). Check PostgreSQL access and run init_db for a fresh database.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
