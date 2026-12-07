"""Integration tests: Python DB-API (sqlite3) на файловій тестовій БД."""

from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest

from student_manager.db_api import (
    find_students_by_group,
    transfer_students_dbapi,
)

from conftest import FileDb


def _group_id_of(db: FileDb, last_name: str) -> int:
    with closing(sqlite3.connect(db.path)) as connection:
        row = connection.execute(
            "SELECT group_id FROM students WHERE last_name = ?",
            (last_name,),
        ).fetchone()
    return int(row[0])


def test_find_students_by_group(file_db: FileDb) -> None:
    rows = find_students_by_group(str(file_db.path), "PI-21")

    assert rows == [("Anna", "Koval", 91.5), ("Oleh", "Melnyk", 84.0)]


def test_find_students_by_unknown_group(file_db: FileDb) -> None:
    assert find_students_by_group(str(file_db.path), "XX-00") == []


def test_parameterized_query_resists_sql_injection(file_db: FileDb) -> None:
    payload = "PI-21' OR '1'='1"

    assert find_students_by_group(str(file_db.path), payload) == []


def test_transfer_dbapi_commit(file_db: FileDb) -> None:
    moved = transfer_students_dbapi(
        str(file_db.path),
        [file_db.seed.anna.id, file_db.seed.oleh.id],
        file_db.seed.pi22.id,
    )

    assert moved == 2
    assert _group_id_of(file_db, "Koval") == file_db.seed.pi22.id
    assert _group_id_of(file_db, "Melnyk") == file_db.seed.pi22.id


def test_transfer_dbapi_rollback(file_db: FileDb) -> None:
    with pytest.raises(ValueError):
        transfer_students_dbapi(
            str(file_db.path),
            [file_db.seed.anna.id, 999999],
            file_db.seed.pi22.id,
        )

    assert _group_id_of(file_db, "Koval") == file_db.seed.pi21.id


def test_transfer_dbapi_rollback_on_foreign_key_violation(
    file_db: FileDb,
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        transfer_students_dbapi(
            str(file_db.path), [file_db.seed.anna.id], 999999
        )

    assert _group_id_of(file_db, "Koval") == file_db.seed.pi21.id
