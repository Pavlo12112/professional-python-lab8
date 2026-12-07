"""Integration tests: обмеження цілісності (FK, UNIQUE, CHECK)."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from student_manager.models import Student
from student_manager.repositories import StudentRepository

from conftest import Seed


def test_foreign_key_is_enforced(session: Session) -> None:
    repository = StudentRepository(session)

    with pytest.raises(IntegrityError):
        repository.add(
            Student(
                first_name="Ghost",
                last_name="Student",
                average_grade=70.0,
                group_id=999,
            )
        )


@pytest.mark.parametrize("grade", [-1.0, 100.5, 1000.0])
def test_check_constraint_rejects_invalid_grade(
    session: Session, seed: Seed, grade: float
) -> None:
    repository = StudentRepository(session)

    with pytest.raises(IntegrityError):
        repository.add(
            Student(
                first_name="Bad",
                last_name="Grade",
                average_grade=grade,
                group_id=seed.pi21.id,
            )
        )


@pytest.mark.parametrize("grade", [0.0, 100.0])
def test_check_constraint_accepts_boundaries(
    session: Session, seed: Seed, grade: float
) -> None:
    saved = StudentRepository(session).add(
        Student(
            first_name="Edge",
            last_name="Case",
            average_grade=grade,
            group_id=seed.pi21.id,
        )
    )

    assert saved.average_grade == grade


def test_unique_email(session: Session, seed: Seed) -> None:
    repository = StudentRepository(session)
    repository.update_email(seed.anna.id, "same@example.com")

    with pytest.raises(IntegrityError):
        repository.update_email(seed.oleh.id, "same@example.com")

    # rollback: у Олега email не збережено
    session.refresh(seed.oleh)
    assert seed.oleh.email is None


def test_several_students_without_email_are_allowed(
    session: Session, seed: Seed
) -> None:
    # NULL не порушує UNIQUE: кілька студентів можуть не мати email
    extra = StudentRepository(session).add(
        Student(
            first_name="Taras",
            last_name="Hrytsenko",
            average_grade=77.0,
            group_id=seed.pi21.id,
        )
    )

    assert extra.email is None
    assert seed.anna.email is None
