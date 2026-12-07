"""Налаштування підключення до бази даних SQLite та фабрики сесій."""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

DEFAULT_DATABASE_URL = "sqlite:///students.db"
DATABASE_URL_ENV = "STUDENT_MANAGER_DB_URL"


def get_database_url() -> str:
    """Повертає URL бази даних (змінна середовища має пріоритет)."""
    return os.getenv(DATABASE_URL_ENV, DEFAULT_DATABASE_URL)


def _configure_sqlite(
    dbapi_connection: Any,
    connection_record: Any,
) -> None:
    """Налаштовує кожне з'єднання SQLite.

    * вмикає перевірку FOREIGN KEY (за замовчуванням вона вимкнена);
    * реєструє py_lower() — регістронезалежне порівняння рядків із
      підтримкою кирилиці (вбудована lower() у SQLite працює лише з ASCII).
    """
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()
    dbapi_connection.create_function(
        "py_lower",
        1,
        lambda value: value.casefold() if value is not None else None,
        deterministic=True,
    )


def create_db_engine(
    url: str | None = None,
    echo: bool = False,
) -> Engine:
    """Створює engine; для SQLite вмикає FOREIGN KEY та потокобезпечний режим.

    FastAPI виконує залежності й endpoints у різних потоках, тому для SQLite
    вимикається check_same_thread; БД у пам'яті використовує StaticPool.
    """
    database_url = url or get_database_url()
    options: dict[str, Any] = {}
    if database_url.startswith("sqlite"):
        options["connect_args"] = {"check_same_thread": False}
        if ":memory:" in database_url or database_url in ("sqlite://", "sqlite:///"):
            options["poolclass"] = StaticPool
    engine = create_engine(database_url, echo=echo, **options)
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _configure_sqlite)
    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Створює фабрику сесій для заданого engine."""
    return sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )


engine = create_db_engine()
SessionLocal = create_session_factory(engine)
