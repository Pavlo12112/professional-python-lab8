"""Integration test: міграції Alembic (upgrade та downgrade)."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _columns(url: str, table: str) -> set[str]:
    engine = create_engine(url)
    try:
        return {column["name"] for column in inspect(engine).get_columns(table)}
    finally:
        engine.dispose()


@pytest.fixture
def alembic_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Config, str]:
    url = f"sqlite:///{(tmp_path / 'migrated.db').as_posix()}"
    monkeypatch.setenv("STUDENT_MANAGER_DB_URL", url)
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    return config, url


def test_upgrade_adds_email_column(alembic_config: tuple[Config, str]) -> None:
    config, url = alembic_config

    command.upgrade(config, "0001")
    assert "email" not in _columns(url, "students")

    command.upgrade(config, "head")
    assert "email" in _columns(url, "students")


def test_downgrade_removes_email_column(
    alembic_config: tuple[Config, str],
) -> None:
    config, url = alembic_config
    command.upgrade(config, "head")

    command.downgrade(config, "0001")

    assert "email" not in _columns(url, "students")
    assert {"id", "first_name", "last_name", "average_grade", "group_id"} <= (
        _columns(url, "students")
    )
