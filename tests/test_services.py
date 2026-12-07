"""Integration tests: сервіс, SQL-агрегації та транзакції."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from student_manager.repositories import GroupRepository, StudentRepository
from student_manager.services import StudentService, transfer_students

from conftest import Seed


def test_group_average(session: Session, seed: Seed) -> None:
    service = StudentService(session)

    # (91.5 + 84.0) / 2
    assert service.get_group_average(seed.pi21.id) == pytest.approx(87.75)


def test_group_average_of_empty_group(session: Session) -> None:
    group = GroupRepository(session).add("EMPTY")

    assert StudentService(session).get_group_average(group.id) == 0.0


def test_best_student(session: Session, seed: Seed) -> None:
    best = StudentService(session).get_best_student()

    assert best is not None
    assert best.last_name == "Bondar"


def test_best_student_when_no_students(session: Session) -> None:
    assert StudentService(session).get_best_student() is None


def test_count_students(session: Session, seed: Seed) -> None:
    service = StudentService(session)

    assert service.count_students() == 3
    assert service.count_students(seed.pi21.id) == 2


def test_group_averages_group_by(session: Session, seed: Seed) -> None:
    averages = StudentService(session).get_group_averages()

    assert [name for name, _ in averages] == ["PI-21", "PI-22"]
    assert averages[0][1] == pytest.approx(87.75)
    assert averages[1][1] == pytest.approx(95.2)


def test_students_with_groups_join(session: Session, seed: Seed) -> None:
    rows = StudentService(session).list_students_with_groups()

    assert ("Anna", "Koval", "PI-21") in rows
    assert ("Iryna", "Bondar", "PI-22") in rows
    assert len(rows) == 3


def test_transfer_students_commit(session: Session, seed: Seed) -> None:
    moved = transfer_students(
        session, [seed.anna.id, seed.oleh.id], seed.pi22.id
    )

    assert moved == 2
    session.refresh(seed.anna)
    session.refresh(seed.oleh)
    assert seed.anna.group_id == seed.pi22.id
    assert seed.oleh.group_id == seed.pi22.id


def test_transfer_rollback_when_student_missing(
    session: Session, seed: Seed
) -> None:
    """Atomicity: перший студент не переводиться, якщо другого немає."""
    with pytest.raises(ValueError):
        transfer_students(session, [seed.anna.id, 999999], seed.pi22.id)

    session.refresh(seed.anna)
    assert seed.anna.group_id == seed.pi21.id
    students = StudentRepository(session)
    assert len(students.find_by_group(seed.pi22.id)) == 1


def test_transfer_rollback_when_group_missing(
    session: Session, seed: Seed
) -> None:
    with pytest.raises(ValueError):
        transfer_students(session, [seed.anna.id], 999999)

    session.refresh(seed.anna)
    assert seed.anna.group_id == seed.pi21.id


def test_best_student_within_group(session: Session, seed: Seed) -> None:
    service = StudentService(session)

    best_pi21 = service.get_best_student(seed.pi21.id)

    assert best_pi21 is not None
    assert best_pi21.last_name == "Koval"


def test_group_statistics(session: Session, seed: Seed) -> None:
    count, average = StudentService(session).get_group_statistics(seed.pi21.id)

    assert count == 2
    assert average == pytest.approx(87.75)
