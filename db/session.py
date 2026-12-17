"""PostgreSQL session factory, readiness check, and default seed initialization (never silently falls back to SQLite)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from db.models import Base, BuildingCategoryRef, Organization

CATEGORIES_SEED: tuple[tuple[str, str], ...] = (
    ("Residential", "Single-family households, apartments, lodging & dormitories"),
    ("Commercial", "Offices, retail, public assembly & municipal buildings"),
    ("Education", "Universities, schools, laboratories & campus halls"),
    ("Industrial", "Manufacturing, steel plants, warehouses & industrial facilities"),
    ("Mixed-use", "Combined multi-purpose buildings"),
    ("Unknown", "Unclassified or insufficient telemetry"),
)


def get_database_url() -> str:
    """Resolve explicit ENERGIX_DATABASE_URL without embedded credentials or silent SQLite fallback."""
    url = (os.getenv("ENERGIX_DATABASE_URL") or "").strip()
    if not url:
        raise RuntimeError("ENERGIX_DATABASE_URL must be configured explicitly (e.g. postgresql+psycopg://...).")
    env = (os.getenv("ENERGIX_ENV") or "development").strip().lower()
    if env in ("production", "prod", "staging", "stage") and url.lower().startswith("sqlite"):
        raise RuntimeError("SQLite is not permitted in staging or production; configure PostgreSQL.")
    return url


def build_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_database_url()
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        future=True,
    )


def check_postgres_ready(engine: Engine) -> tuple[bool, str | None]:
    """Verify live PostgreSQL readiness explicitly without masking connection errors."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, None
    except SQLAlchemyError as exc:
        return False, f"PostgreSQL unavailable: {exc}"


@contextmanager
def db_session(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def seed_reference_data(session: Session) -> None:
    """Idempotently populate building categories and default organization."""
    for code, desc in CATEGORIES_SEED:
        if session.get(BuildingCategoryRef, code) is None:
            session.add(BuildingCategoryRef(code=code, description=desc))
    if session.get(Organization, "org_default") is None:
        session.add(
            Organization(
                id="org_default",
                name="ENERGIX Default Organization",
                slug="default",
            )
        )


def init_schema_direct(engine: Engine) -> None:
    """Create schema cleanly (also run via Alembic in production migrations)."""
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with db_session(factory) as s:
        seed_reference_data(s)
