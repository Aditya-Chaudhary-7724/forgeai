"""Engine/session factory. DATABASE_URL: Postgres in docker-compose, SQLite fallback locally."""

from __future__ import annotations

from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from forgeai.config import get_settings


@lru_cache(maxsize=8)
def get_engine(url: str | None = None) -> Engine:
    url = url or get_settings().database_url
    kw: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kw["connect_args"] = {"check_same_thread": False}  # API background threads share the engine
    return create_engine(url, **kw)


def session_factory(url: str | None = None) -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(url), expire_on_commit=False)


def init_db(url: str | None = None) -> None:
    """Create tables directly (tests / local SQLite). Production uses `alembic upgrade head`."""
    from forgeai.db.models import Base

    Base.metadata.create_all(get_engine(url))
