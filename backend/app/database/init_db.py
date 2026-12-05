"""Database schema initialization helper."""

from __future__ import annotations

from sqlalchemy.engine import Engine

from backend.app.database.session import Base, get_engine
from backend.app.models import entities  # noqa: F401


def init_db(engine: Engine | None = None) -> None:
    """Create all tables if they do not exist (used for tests or quick local startup)."""
    target_engine = engine or get_engine()
    Base.metadata.create_all(bind=target_engine)
