"""Integration tests: Repository + SQLAlchemy + SQLite (CRUD)."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from student_manager.models import Student
from student_manager.repositories import GroupRepository, StudentRepository

from conftest import Seed


# --- Create --------------------------------------------------------------
def test_add_student(session: Session) -> None:
    group = GroupRepository(session).add("PI-21")
    repository = StudentRepository(session)

    saved = repository.add(
        Student(
            first_name="Anna",
            last_name="Koval",
            average_grade=91.5,
            group_id=group.id,
        )
    )

    assert saved.id is not None
    assert saved.first_name == "Anna"
    assert saved.average_grade == 91.5
    assert saved.email is None


def test_add_group(session: Session) -> None:
    group = GroupRepository(session).add("PI-21")

    assert group.id is not None
    assert group.name == "PI-21"


# --- Read ----------------------------------------------------------------
def test_get_student(session: Session, seed: Seed) -> None:
    loaded = StudentRepository(session).get_by_id(seed.oleh.id)

    assert loaded is not None
    assert loaded.last_name == "Melnyk"


def test_get_student_missing_returns_none(session: Session) -> None:
    assert StudentRepository(session).get_by_id(999) is None


def test_get_all_students(session: Session, seed: Seed) -> None:
    students = StudentRepository(session).get_all()

    assert [s.last_name for s in students] == ["Koval", "Melnyk", "Bondar"]


def test_find_by_last_name(session: Session, seed: Seed) -> None:
    found = StudentRepository(session).find_by_last_name("Koval")

    assert len(found) == 1
    assert found[0].first_name == "Anna"


def test_find_by_last_name_not_found(session: Session, seed: Seed) -> None:
    assert StudentRepository(session).find_by_last_name("Nobody") == []


def test_filter_by_group(session: Session, seed: Seed) -> None:
    found = StudentRepository(session).find_by_group(seed.pi21.id)

    assert [s.last_name for s in found] == ["Koval", "Melnyk"]


def test_filter_by_group_other_group(session: Session, seed: Seed) -> None:
    found = StudentRepository(session).find_by_group(seed.pi22.id)

    assert [s.last_name for s in found] == ["Bondar"]


def test_pagination(session: Session, seed: Seed) -> None:
    repository = StudentRepository(session)

    first_page = repository.get_page(page=1, page_size=2)
    second_page = repository.get_page(page=2, page_size=2)

    assert len(first_page) == 2
    assert [s.last_name for s in second_page] == ["Bondar"]


def test_pagination_invalid_arguments(session: Session) -> None:
    with pytest.raises(ValueError):
        StudentRepository(session).get_page(page=0, page_size=10)


def test_group_get_by_name(session: Session, seed: Seed) -> None:
    repository = GroupRepository(session)

    assert repository.get_by_name("PI-22") is not None
    assert repository.get_by_name("XX-00") is None


def test_group_relationship_one_to_many(session: Session, seed: Seed) -> None:
    session.refresh(seed.pi21)

    assert {s.last_name for s in seed.pi21.students} == {"Koval", "Melnyk"}
    assert seed.anna.group.name == "PI-21"


# --- Update --------------------------------------------------------------
def test_update_grade(session: Session, seed: Seed) -> None:
    updated = StudentRepository(session).update_grade(seed.anna.id, 95.0)

    assert updated is not None
    assert updated.average_grade == 95.0


def test_update_grade_missing_student(session: Session) -> None:
    assert StudentRepository(session).update_grade(999, 50.0) is None


def test_update_email(session: Session, seed: Seed) -> None:
    updated = StudentRepository(session).update_email(
        seed.anna.id, "anna@example.com"
    )

    assert updated is not None
    assert updated.email == "anna@example.com"


def test_move_student_to_other_group(session: Session, seed: Seed) -> None:
    moved = StudentRepository(session).move_to_group(
        seed.anna.id, seed.pi22.id
    )

    assert moved is not None
    assert moved.group_id == seed.pi22.id


def test_rename_group(session: Session, seed: Seed) -> None:
    renamed = GroupRepository(session).rename(seed.pi21.id, "PI-31")

    assert renamed is not None
    assert renamed.name == "PI-31"


# --- Delete --------------------------------------------------------------
def test_delete_student(session: Session, seed: Seed) -> None:
    repository = StudentRepository(session)

    result = repository.delete(seed.iryna.id)

    assert result is True
    assert repository.get_by_id(seed.iryna.id) is None


def test_delete_missing_student(session: Session) -> None:
    assert StudentRepository(session).delete(999) is False


def test_delete_group_cascades_to_students(
    session: Session, seed: Seed
) -> None:
    students = StudentRepository(session)
    anna_id, oleh_id = seed.anna.id, seed.oleh.id

    assert GroupRepository(session).delete(seed.pi21.id) is True

    assert students.get_by_id(anna_id) is None
    assert students.get_by_id(oleh_id) is None
    assert students.get_by_id(seed.iryna.id) is not None


# --- Обробка IntegrityError ---------------------------------------------
def test_duplicate_group_name_rolls_back_session(session: Session) -> None:
    repository = GroupRepository(session)
    repository.add("PI-21")

    with pytest.raises(IntegrityError):
        repository.add("PI-21")

    # Після rollback сесія залишається робочою
    assert repository.get_by_name("PI-21") is not None
    assert repository.add("PI-22").id is not None


# --- Пошук для REST API (search) ---------------------------------------
def test_search_combines_filters(session: Session, seed: Seed) -> None:
    found = StudentRepository(session).search(
        group_id=seed.pi21.id, min_grade=90
    )

    assert [s.last_name for s in found] == ["Koval"]


def test_search_is_case_insensitive_and_supports_cyrillic(
    session: Session, seed: Seed
) -> None:
    repository = StudentRepository(session)
    repository.add(
        Student(
            first_name="Іван",
            last_name="Ковальчук",
            average_grade=70.0,
            group_id=seed.pi21.id,
        )
    )

    assert len(repository.search(last_name="KOVAL")) == 1
    assert len(repository.search(last_name="ковальчук")) == 1


def test_search_sorts_and_paginates(session: Session, seed: Seed) -> None:
    repository = StudentRepository(session)

    best_first = repository.search(
        sort_by="average_grade", descending=True, limit=2, offset=0
    )
    rest = repository.search(
        sort_by="average_grade", descending=True, limit=2, offset=2
    )

    assert [s.last_name for s in best_first] == ["Bondar", "Koval"]
    assert [s.last_name for s in rest] == ["Melnyk"]


def test_search_rejects_unknown_sort_field(session: Session) -> None:
    with pytest.raises(ValueError):
        StudentRepository(session).search(sort_by="password")  # type: ignore[arg-type]


def test_update_fields_changes_only_given_values(
    session: Session, seed: Seed
) -> None:
    updated = StudentRepository(session).update_fields(
        seed.anna, {"average_grade": 99.0}
    )

    assert updated.average_grade == 99.0
    assert updated.first_name == "Anna"
