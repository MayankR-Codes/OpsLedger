"""Phase 01: PostgreSQL engine/session boundary.

An Engine manages pooled connections; each request obtains a short-lived
Session. The app never creates tables or seeds data implicitly on startup.
"""

from functools import lru_cache
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, URL, make_url
from sqlalchemy.orm import Session

from app.config import get_settings


def postgres_url(raw: str) -> URL:
    """Normalize provider URLs to Psycopg 3 without logging credentials."""
    if not raw or not raw.strip():
        raise ValueError("PostgreSQL connection URL is missing; configure .env.")
    try:
        url = make_url(raw.strip())
    except Exception:
        raise ValueError("Invalid PostgreSQL connection URL.") from None
    if url.drivername not in {"postgres", "postgresql", "postgresql+psycopg"}:
        raise ValueError("Use a PostgreSQL URL with the Psycopg 3 driver.")
    if not url.database:
        raise ValueError("PostgreSQL URL must specify a database name.")
    return url.set(drivername="postgresql+psycopg")


def database_identity(url: URL) -> tuple[str, int, str]:
    """Ignore username, password and SSL options when comparing database targets."""
    host = (url.host or "localhost").lower().rstrip(".")
    if host.endswith(".neon.tech"):
        host = host.replace("-pooler.", ".", 1)
    return (host, url.port or 5432, url.database or "")


def validate_test_target(main: URL, test: URL) -> None:
    # Reject the same database even via Neon's direct and pooled host aliases.
    if database_identity(main) == database_identity(test):
        raise ValueError("TEST_DATABASE_URL must identify a different database from DATABASE_URL.")


def configured_url(*, test: bool = False) -> URL:
    settings = get_settings()
    main = postgres_url(settings.database_url.get_secret_value() if settings.database_url else "")
    if not test:
        return main
    target = postgres_url(settings.test_database_url.get_secret_value() if settings.test_database_url else "")
    validate_test_target(main, target)
    return target


def make_engine(url: URL) -> Engine:
    # pool_pre_ping detects stale connections; connect_timeout bounds failed connects.
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5}, hide_parameters=True)


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    return make_engine(configured_url())


def get_db() -> Iterator[Session]:
    """FastAPI dependency; always close the request-owned session."""
    with Session(get_engine()) as session:
        yield session
