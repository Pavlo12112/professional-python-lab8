"""Робота з SQLite через стандартний Python DB-API (модуль sqlite3)."""

from __future__ import annotations

import sqlite3
from contextlib import closing


def find_students_by_group(
    database_path: str,
    group_name: str,
) -> list[tuple[str, str, float]]:
    """Параметризований пошук студентів за назвою групи (без ORM)."""
    with closing(sqlite3.connect(database_path)) as connection:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT
                students.first_name,
                students.last_name,
                students.average_grade
            FROM students
            JOIN groups
                ON students.group_id = groups.id
            WHERE groups.name = ?
            ORDER BY students.last_name
            """,
            (group_name,),
        )
        rows: list[tuple[str, str, float]] = cursor.fetchall()
        return rows


def transfer_students_dbapi(
    database_path: str,
    student_ids: list[int],
    new_group_id: int,
) -> int:
    """Масове переведення студентів через DB-API з commit/rollback."""
    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        cursor = connection.cursor()
        moved = 0
        for student_id in student_ids:
            cursor.execute(
                "UPDATE students SET group_id = ? WHERE id = ?",
                (new_group_id, student_id),
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Student {student_id} not found")
            moved += 1
        connection.commit()
        return moved
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
