"""Database schema and Alembic migration lifecycle tests."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_alembic_upgrade_and_downgrade_cycle(tmp_path: Path):
    db_path = tmp_path / "alembic_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    root_dir = Path(__file__).resolve().parents[2]

    cfg = Config(str(root_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(root_dir / "backend" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "head")
    engine = create_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    expected_tables = {
        "agents",
        "conversations",
        "transcript_messages",
        "policies",
        "evaluations",
        "policy_violations",
        "evaluation_traces",
        "audit_logs",
    }
    assert expected_tables.issubset(tables)
    engine.dispose()

    command.downgrade(cfg, "base")
    engine = create_engine(db_url)
    tables_after_down = set(inspect(engine).get_table_names())
    assert expected_tables.isdisjoint(tables_after_down)
    engine.dispose()

    command.upgrade(cfg, "head")
