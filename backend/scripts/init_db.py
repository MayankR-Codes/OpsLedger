"""Create initial PostgreSQL tables: python -m scripts.init_db.

create_all checks whether tables exist; it does not drop or overwrite them.
Future schema changes should use migrations rather than destructive resets.
"""

from sqlalchemy.exc import SQLAlchemyError

from app.db import get_engine
from app.models import Base


def main() -> int:
    try:
        Base.metadata.create_all(get_engine())
    except (SQLAlchemyError, ValueError, ImportError) as exc:
        # Avoid displaying a connection URL, hostname, SQL parameters or password.
        print(f"Database initialization failed ({type(exc).__name__}). Check PostgreSQL connectivity and .env.")
        return 1
    print(f"Initialized {len(Base.metadata.tables)} PostgreSQL tables (existing rows preserved).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
