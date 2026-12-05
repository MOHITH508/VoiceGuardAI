"""Shared Pytest fixtures using isolated temporary SQLite databases."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.database.init_db import init_db
from backend.app.database.session import get_session_factory, reset_db_globals
from backend.app.main import create_app
from backend.app.services.policy_service import ensure_default_policies


@pytest.fixture()
def test_db_url(tmp_path: Path) -> str:
    db_file = tmp_path / "test_voiceguard.db"
    return f"sqlite:///{db_file.as_posix()}"


@pytest.fixture()
def client(test_db_url: str, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-secret")
    monkeypatch.setenv("LLM_PROVIDER", "none")
    get_settings.cache_clear()
    reset_db_globals(test_db_url)
    init_db()
    with get_session_factory()() as db:
        ensure_default_policies(db, "1.0.0")

    app = create_app()
    with TestClient(app) as test_client:
        yield test_client

    get_settings.cache_clear()
    reset_db_globals()


@pytest.fixture()
def db_session(test_db_url: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    get_settings.cache_clear()
    reset_db_globals(test_db_url)
    init_db()
    factory = get_session_factory()
    with factory() as db:
        ensure_default_policies(db, "1.0.0")
        yield db
    get_settings.cache_clear()
    reset_db_globals()
