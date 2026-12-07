"""Repository Pattern: persistence layer для груп і студентів."""

from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from student_manager.models import Group, Student


class GroupRepository:
    """Доступ до таблиці groups."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, name: str) -> Group:
        group = Group(name=name)
        try:
            self.session.add(group)
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            raise
        self.session.refresh(group)
        return group

    def get_by_id(self, group_id: int) -> Group | None:
        return self.session.get(Group, group_id)

    def get_by_name(self, name: str) -> Group | None:
        statement = select(Group).where(Group.name == name)
        return self.session.scalar(statement)

    def get_all(self) -> list[Group]:
        statement = select(Group).order_by(Group.name)
        return list(self.session.scalars(statement))

    def rename(self, group_id: int, new_name: str) -> Group | None:
        group = self.get_by_id(group_id)
        if group is None:
            return None
        try:
            group.name = new_name
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            raise
        self.session.refresh(group)
        return group

    def delete(self, group_id: int) -> bool:
        """Видаляє групу разом зі студентами (cascade)."""
        group = self.get_by_id(group_id)
        if group is None:
            return False
        self.session.delete(group)
        self.session.commit()
        return True


SortField = Literal["id", "last_name", "average_grade"]

SORT_COLUMNS = {
    "id": Student.id,
    "last_name": Student.last_name,
    "average_grade": Student.average_grade,
}


class StudentRepository:
    """Доступ до таблиці students (CRUD, пошук, фільтрація)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    # --- Create ---------------------------------------------------------
    def add(self, student: Student) -> Student:
        try:
            self.session.add(student)
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            raise
        self.session.refresh(student)
        return student

    # --- Read -----------------------------------------------------------
    def get_by_id(self, student_id: int) -> Student | None:
        return self.session.get(Student, student_id)

    def get_all(self) -> list[Student]:
        statement = select(Student).order_by(Student.id)
        return list(self.session.scalars(statement))

    def get_page(self, page: int, page_size: int) -> list[Student]:
        """Пагінація: сторінки нумеруються з 1."""
        if page < 1 or page_size < 1:
            raise ValueError("page and page_size must be >= 1")
        statement = (
            select(Student)
            .order_by(Student.id)
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
        return list(self.session.scalars(statement))

    def find_by_last_name(self, last_name: str) -> list[Student]:
        statement = (
            select(Student)
            .where(Student.last_name == last_name)
            .order_by(Student.id)
        )
        return list(self.session.scalars(statement))

    def find_by_group(self, group_id: int) -> list[Student]:
        statement = (
            select(Student)
            .where(Student.group_id == group_id)
            .order_by(Student.last_name)
        )
        return list(self.session.scalars(statement))

    def search(
        self,
        *,
        group_id: int | None = None,
        last_name: str | None = None,
        min_grade: float | None = None,
        sort_by: SortField = "id",
        descending: bool = False,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[Student]:
        """Комбінований пошук: фільтри + сортування + пагінація."""
        if sort_by not in SORT_COLUMNS:
            raise ValueError(f"Unknown sort field: {sort_by}")
        statement = select(Student)
        if group_id is not None:
            statement = statement.where(Student.group_id == group_id)
        if last_name is not None:
            statement = statement.where(
                func.py_lower(Student.last_name) == last_name.casefold()
            )
        if min_grade is not None:
            statement = statement.where(Student.average_grade >= min_grade)
        column = SORT_COLUMNS[sort_by]
        ordering = column.desc() if descending else column.asc()
        statement = statement.order_by(ordering, Student.id)
        if limit is not None:
            statement = statement.limit(limit).offset(offset)
        return list(self.session.scalars(statement))

    # --- Update ---------------------------------------------------------
    def update_fields(
        self,
        student: Student,
        updates: dict[str, Any],
    ) -> Student:
        """Часткове оновлення (PATCH): змінює лише передані поля."""
        try:
            for field, value in updates.items():
                setattr(student, field, value)
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            raise
        self.session.refresh(student)
        return student

    def update_grade(self, student_id: int, grade: float) -> Student | None:
        student = self.get_by_id(student_id)
        if student is None:
            return None
        try:
            student.average_grade = grade
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            raise
        self.session.refresh(student)
        return student

    def update_email(self, student_id: int, email: str | None) -> Student | None:
        student = self.get_by_id(student_id)
        if student is None:
            return None
        try:
            student.email = email
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            raise
        self.session.refresh(student)
        return student

    def move_to_group(self, student_id: int, group_id: int) -> Student | None:
        """Переведення одного студента до іншої групи."""
        student = self.get_by_id(student_id)
        if student is None:
            return None
        try:
            student.group_id = group_id
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            raise
        self.session.refresh(student)
        return student

    # --- Delete ---------------------------------------------------------
    def delete(self, student_id: int) -> bool:
        student = self.get_by_id(student_id)
        if student is None:
            return False
        self.session.delete(student)
        self.session.commit()
        return True
