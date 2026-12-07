"""Service layer: бізнес-логіка поверх persistence layer."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from student_manager.models import Group, Student


class StudentService:
    """Агрегації та вибірки, що виконуються на рівні SQL."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_group_average(self, group_id: int) -> float:
        """Середній бал групи (SQL AVG); 0.0 для порожньої групи."""
        statement = select(func.avg(Student.average_grade)).where(
            Student.group_id == group_id
        )
        result = self.session.scalar(statement)
        if result is None:
            return 0.0
        return float(result)

    def get_best_student(self, group_id: int | None = None) -> Student | None:
        """Студент із найвищим середнім балом (за потреби — у межах групи)."""
        statement = select(Student)
        if group_id is not None:
            statement = statement.where(Student.group_id == group_id)
        statement = statement.order_by(
            Student.average_grade.desc(), Student.id
        ).limit(1)
        return self.session.scalar(statement)

    def get_group_statistics(self, group_id: int) -> tuple[int, float]:
        """Кількість студентів і середній бал групи."""
        return (
            self.count_students(group_id),
            self.get_group_average(group_id),
        )

    def count_students(self, group_id: int | None = None) -> int:
        """Кількість студентів (SQL COUNT), за потреби в одній групі."""
        statement = select(func.count(Student.id))
        if group_id is not None:
            statement = statement.where(Student.group_id == group_id)
        return int(self.session.scalar(statement) or 0)

    def get_group_averages(self) -> list[tuple[str, float]]:
        """Середній бал по групах (JOIN + GROUP BY)."""
        statement = (
            select(Group.name, func.avg(Student.average_grade))
            .join(Student, Student.group_id == Group.id)
            .group_by(Group.name)
            .order_by(Group.name)
        )
        return [
            (name, float(average))
            for name, average in self.session.execute(statement)
        ]

    def list_students_with_groups(self) -> list[tuple[str, str, str]]:
        """Ім'я, прізвище та назва групи (JOIN)."""
        statement = (
            select(Student.first_name, Student.last_name, Group.name)
            .join(Group, Student.group_id == Group.id)
            .order_by(Group.name, Student.last_name)
        )
        return [
            (first_name, last_name, group_name)
            for first_name, last_name, group_name in self.session.execute(
                statement
            )
        ]


def transfer_students(
    session: Session,
    student_ids: list[int],
    new_group_id: int,
) -> int:
    """Масове переведення студентів до іншої групи як єдина транзакція.

    Якщо хоча б одного студента (або цільову групу) не знайдено, всі
    зміни скасовуються через rollback (властивість Atomicity).
    Повертає кількість переведених студентів.
    """
    try:
        if session.get(Group, new_group_id) is None:
            raise ValueError("Group not found")
        for student_id in student_ids:
            student = session.get(Student, student_id)
            if student is None:
                raise ValueError("Student not found")
            student.group_id = new_group_id
        session.commit()
    except Exception:
        session.rollback()
        raise
    return len(student_ids)
