"""Fixtures для integration tests: окрема тестова БД SQLite."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from student_manager.api import app
from student_manager.database import create_db_engine, create_session_factory
from student_manager.dependencies import (
    HttpClientSettings,
    get_http_settings,
    get_session,
)
from student_manager.models import Base, Group, Student
from student_manager.repositories import GroupRepository, StudentRepository


@dataclass
class Seed:
    """Початкові дані: дві групи та три студенти."""

    pi21: Group
    pi22: Group
    anna: Student
    oleh: Student
    iryna: Student


def seed_data(session: Session) -> Seed:
    groups = GroupRepository(session)
    students = StudentRepository(session)
    pi21 = groups.add("PI-21")
    pi22 = groups.add("PI-22")
    anna = students.add(
        Student(
            first_name="Anna",
            last_name="Koval",
            average_grade=91.5,
            group_id=pi21.id,
        )
    )
    oleh = students.add(
        Student(
            first_name="Oleh",
            last_name="Melnyk",
            average_grade=84.0,
            group_id=pi21.id,
        )
    )
    iryna = students.add(
        Student(
            first_name="Iryna",
            last_name="Bondar",
            average_grade=95.2,
            group_id=pi22.id,
        )
    )
    return Seed(pi21, pi22, anna, oleh, iryna)


@pytest.fixture
def engine() -> Iterator[Engine]:
    """Тестова БД у пам'яті (створюється й видаляється для кожного тесту)."""
    test_engine = create_db_engine("sqlite:///:memory:")
    Base.metadata.create_all(test_engine)
    yield test_engine
    Base.metadata.drop_all(test_engine)
    test_engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    factory = create_session_factory(engine)
    with factory() as db_session:
        yield db_session


@pytest.fixture
def seed(session: Session) -> Seed:
    return seed_data(session)


@dataclass
class FileDb:
    """Тестова БД у файлі (потрібна для DB-API та міграцій)."""

    path: Path
    engine: Engine
    seed: Seed

    @property
    def url(self) -> str:
        return f"sqlite:///{self.path.as_posix()}"


@pytest.fixture
def file_db(tmp_path: Path) -> Iterator[FileDb]:
    path = tmp_path / "test_students.db"
    file_engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(file_engine)
    factory = create_session_factory(file_engine)
    with factory() as db_session:
        data = seed_data(db_session)
    yield FileDb(path=path, engine=file_engine, seed=data)
    file_engine.dispose()


# ===================== Fixtures та helpers для API tests ====================
@pytest.fixture
def api_overrides(tmp_path: Path) -> Iterator[HttpClientSettings]:
    """Підміняє БД на окрему тестову (файл у tmp_path) та HTTP-налаштування.

    Внутрішні HTTP-запити batch-endpoints йдуть не в мережу, а напряму
    в застосунок через ASGITransport; затримки retry вимкнені.
    """
    path = tmp_path / "api_test.db"
    api_engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(api_engine)
    factory = create_session_factory(api_engine)

    def override_get_session() -> Iterator[Session]:
        with factory() as db_session:
            yield db_session

    settings = HttpClientSettings(
        base_url="http://test",
        transport=httpx.ASGITransport(app=app),
        base_delay=0.0,
    )
    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_http_settings] = lambda: settings
    yield settings
    app.dependency_overrides.clear()
    api_engine.dispose()


@pytest.fixture
def client(api_overrides: HttpClientSettings) -> TestClient:
    # TestClient без `with`: lifespan (перевірка робочої БД) не запускається.
    return TestClient(app)


def create_group(client: TestClient, name: str = "PI-21") -> dict[str, Any]:
    response = client.post("/groups", json={"name": name})
    assert response.status_code == 201
    data: dict[str, Any] = response.json()
    return data


def create_student(
    client: TestClient,
    group_id: int,
    first_name: str = "Anna",
    last_name: str = "Koval",
    grade: float = 91.5,
    email: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "first_name": first_name,
        "last_name": last_name,
        "group_id": group_id,
        "average_grade": grade,
    }
    if email is not None:
        payload["email"] = email
    response = client.post("/students", json=payload)
    assert response.status_code == 201
    data: dict[str, Any] = response.json()
    return data
