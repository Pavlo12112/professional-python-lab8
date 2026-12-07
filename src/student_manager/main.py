"""Консольний застосунок Student Manager (Lab_01 + persistence layer)."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from student_manager.database import SessionLocal, engine
from student_manager.db_api import (
    find_students_by_group,
    transfer_students_dbapi,
)
from student_manager.models import Group, Student
from student_manager.repositories import GroupRepository, StudentRepository
from student_manager.services import StudentService, transfer_students

DEMO_DATA: list[tuple[str, str, float, str]] = [
    ("Anna", "Koval", 91.5, "PI-21"),
    ("Oleh", "Melnyk", 84.0, "PI-21"),
    ("Andrii", "Shevchenko", 88.7, "PI-21"),
    ("Iryna", "Bondar", 95.2, "PI-22"),
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="student-manager",
        description="Облік студентів (SQLite + SQLAlchemy + Alembic).",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("demo", help="повний демонстраційний сценарій")

    serve = sub.add_parser("serve", help="запустити REST API (uvicorn)")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    sub.add_parser("list", help="вивести всіх студентів")
    sub.add_parser("best", help="найкращий студент")
    sub.add_parser("report", help="середній бал по групах (GROUP BY)")

    add = sub.add_parser("add", help="додати студента")
    add.add_argument("first_name")
    add.add_argument("last_name")
    add.add_argument("group")
    add.add_argument("grade", type=float)
    add.add_argument("--email", default=None)

    find_name = sub.add_parser("find-name", help="пошук за прізвищем")
    find_name.add_argument("last_name")

    find_group = sub.add_parser("find-group", help="пошук за групою (ORM)")
    find_group.add_argument("group")

    dbapi = sub.add_parser("find-group-dbapi", help="пошук за групою (DB-API)")
    dbapi.add_argument("group")

    average = sub.add_parser("average", help="середній бал групи")
    average.add_argument("group")

    grade = sub.add_parser("set-grade", help="змінити середній бал")
    grade.add_argument("student_id", type=int)
    grade.add_argument("grade", type=float)

    transfer = sub.add_parser("transfer", help="перевести студентів до групи")
    transfer.add_argument("group")
    transfer.add_argument("student_ids", type=int, nargs="+")

    delete = sub.add_parser("delete", help="видалити студента")
    delete.add_argument("student_id", type=int)
    return parser


def format_student(student: Student) -> str:
    return (
        f"{student.id:3} {student.full_name:25} "
        f"{student.group.name:8} {student.average_grade:6.2f}"
    )


def print_students(students: Sequence[Student]) -> None:
    if not students:
        print("(нічого не знайдено)")
        return
    for student in students:
        print(format_student(student))


def get_or_create_group(repository: GroupRepository, name: str) -> Group:
    group = repository.get_by_name(name)
    if group is None:
        group = repository.add(name)
    return group


def require_group(repository: GroupRepository, name: str) -> Group:
    group = repository.get_by_name(name)
    if group is None:
        raise ValueError(f"Group {name!r} not found")
    return group


def run_demo(session: Session) -> None:
    groups = GroupRepository(session)
    students = StudentRepository(session)
    service = StudentService(session)
    database_path = str(engine.url.database)

    print("== CREATE: додаємо групи та студентів ==")
    for first, last, grade, group_name in DEMO_DATA:
        group = get_or_create_group(groups, group_name)
        if not students.find_by_last_name(last):
            students.add(
                Student(
                    first_name=first,
                    last_name=last,
                    average_grade=grade,
                    group_id=group.id,
                )
            )

    print("\n== READ: усі студенти ==")
    print_students(students.get_all())

    print("\n== READ: пошук за прізвищем 'Koval' ==")
    print_students(students.find_by_last_name("Koval"))

    pi21 = require_group(groups, "PI-21")
    pi22 = require_group(groups, "PI-22")

    print("\n== ORM: студенти групи PI-21 ==")
    print_students(students.find_by_group(pi21.id))

    print("\n== DB-API: параметризований пошук групи PI-21 ==")
    for row in find_students_by_group(database_path, "PI-21"):
        print(row)

    print("\n== SQL AVG / COUNT / GROUP BY ==")
    print(f"Середній бал PI-21: {service.get_group_average(pi21.id):.2f}")
    print(f"Кількість студентів: {service.count_students()}")
    for name, average in service.get_group_averages():
        print(f"  {name}: {average:.2f}")

    best = service.get_best_student()
    if best is not None:
        print(f"Найкращий студент: {best.full_name} ({best.average_grade})")

    print("\n== UPDATE: зміна середнього балу ==")
    melnyk = students.find_by_last_name("Melnyk")[0]
    updated = students.update_grade(melnyk.id, 86.0)
    if updated is not None:
        print(format_student(updated))
        students.update_grade(melnyk.id, 84.0)

    print("\n== ТРАНЗАКЦІЯ: успішне переведення (commit) ==")
    ids = [s.id for s in students.find_by_group(pi21.id)][:2]
    moved = transfer_students(session, ids, pi22.id)
    print(f"Переведено студентів: {moved}")
    print_students(students.find_by_group(pi22.id))

    print("\n== ТРАНЗАКЦІЯ: помилка (rollback) ==")
    try:
        transfer_students(session, [ids[0], 999999], pi21.id)
    except ValueError as error:
        print(f"Помилка: {error}. Зміни скасовано.")
    session.expire_all()
    print_students(students.find_by_group(pi22.id))

    print("\n== ТРАНЗАКЦІЯ через DB-API: повернення назад ==")
    print(f"Переведено: {transfer_students_dbapi(database_path, ids, pi21.id)}")
    session.expire_all()
    print_students(students.find_by_group(pi21.id))


def execute(args: argparse.Namespace, session: Session) -> None:
    groups = GroupRepository(session)
    students = StudentRepository(session)
    service = StudentService(session)

    match args.command:
        case "demo" | None:
            run_demo(session)
        case "serve":
            import uvicorn

            uvicorn.run(
                "student_manager.api:app",
                host=args.host,
                port=args.port,
            )
        case "list":
            print_students(students.get_all())
        case "best":
            best = service.get_best_student()
            print(format_student(best) if best else "(студентів немає)")
        case "report":
            for name, average in service.get_group_averages():
                print(f"{name:8} {average:6.2f}")
        case "add":
            group = get_or_create_group(groups, args.group)
            student = students.add(
                Student(
                    first_name=args.first_name,
                    last_name=args.last_name,
                    average_grade=args.grade,
                    group_id=group.id,
                    email=args.email,
                )
            )
            print("Додано:", format_student(student))
        case "find-name":
            print_students(students.find_by_last_name(args.last_name))
        case "find-group":
            group = require_group(groups, args.group)
            print_students(students.find_by_group(group.id))
        case "find-group-dbapi":
            rows = find_students_by_group(
                str(engine.url.database), args.group
            )
            for row in rows:
                print(row)
            if not rows:
                print("(нічого не знайдено)")
        case "average":
            group = require_group(groups, args.group)
            print(f"{service.get_group_average(group.id):.2f}")
        case "set-grade":
            student = students.update_grade(args.student_id, args.grade)
            if student is None:
                raise ValueError(f"Student {args.student_id} not found")
            print("Оновлено:", format_student(student))
        case "transfer":
            group = require_group(groups, args.group)
            moved = transfer_students(session, args.student_ids, group.id)
            print(f"Переведено студентів: {moved}")
        case "delete":
            if not students.delete(args.student_id):
                raise ValueError(f"Student {args.student_id} not found")
            print("Студента видалено.")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if not inspect(engine).has_table("students"):
        print(
            "База даних не ініціалізована. Виконайте: alembic upgrade head",
            file=sys.stderr,
        )
        return 1

    with SessionLocal() as session:
        try:
            execute(args, session)
        except (ValueError, IntegrityError) as error:
            print(f"Помилка: {error}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
