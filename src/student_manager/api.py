"""Асинхронний REST API на FastAPI для застосунку Student Manager."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from student_manager import external_api
from student_manager.database import engine
from student_manager.dependencies import (
    HttpClientSettings,
    get_http_settings,
    get_session,
)
from student_manager.models import Group, Student
from student_manager.repositories import GroupRepository, StudentRepository
from student_manager.schemas import (
    BatchGroupsRequest,
    BatchStudentsRequest,
    GroupCreate,
    GroupResponse,
    GroupStatistics,
    StudentCreate,
    StudentResponse,
    StudentUpdate,
    TransferRequest,
    TransferResponse,
)
from student_manager.services import StudentService, transfer_students

SessionDep = Annotated[Session, Depends(get_session)]
HttpSettingsDep = Annotated[HttpClientSettings, Depends(get_http_settings)]

TAGS_METADATA = [
    {"name": "system", "description": "Службові endpoints."},
    {"name": "students", "description": "CRUD, пошук і переведення студентів."},
    {"name": "groups", "description": "Групи та їхня статистика."},
    {"name": "async", "description": "Паралельні HTTP-запити (Task, gather, Semaphore, retry)."},
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Перевіряє при старті, що БД створена міграціями Alembic."""
    if not inspect(engine).has_table("students"):
        raise RuntimeError(
            "База даних не ініціалізована. Виконайте: alembic upgrade head"
        )
    yield


app = FastAPI(
    title="Student Manager API",
    version="0.8.0",
    description="REST API обліку студентів: FastAPI + Pydantic + SQLAlchemy.",
    openapi_tags=TAGS_METADATA,
    lifespan=lifespan,
)
app.state.http_settings = HttpClientSettings()


@app.exception_handler(IntegrityError)
async def integrity_error_handler(
    request: Request,
    exc: IntegrityError,
) -> JSONResponse:
    """Порушення UNIQUE/FOREIGN KEY/CHECK перетворюється на 409 Conflict."""
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": "Integrity constraint violated (duplicate or invalid reference)"},
    )


# ---------------------------------------------------------------- helpers
def get_student_or_404(session: Session, student_id: int) -> Student:
    student = StudentRepository(session).get_by_id(student_id)
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Student not found",
        )
    return student


def get_group_or_404(session: Session, group_id: int) -> Group:
    group = GroupRepository(session).get_by_id(group_id)
    if group is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Group not found",
        )
    return group


def build_group_statistics(session: Session, group: Group) -> GroupStatistics:
    service = StudentService(session)
    count, average = service.get_group_statistics(group.id)
    best = service.get_best_student(group.id)
    return GroupStatistics(
        group_id=group.id,
        group_name=group.name,
        students_count=count,
        average_grade=round(average, 2),
        best_student=StudentResponse.model_validate(best) if best else None,
    )


# ----------------------------------------------------------------- system
@app.get("/", tags=["system"])
async def root() -> dict[str, str]:
    return {"message": "API is running"}


# --------------------------------------------------------------- students
@app.get(
    "/students/search",
    response_model=list[StudentResponse],
    tags=["students"],
    summary="Пошук студентів (синонім GET /students)",
)
@app.get(
    "/students",
    response_model=list[StudentResponse],
    tags=["students"],
    summary="Список студентів із фільтрами, сортуванням і пагінацією",
)
async def get_students(
    session: SessionDep,
    group_id: Annotated[int | None, Query(gt=0, description="фільтр за групою")] = None,
    last_name: Annotated[str | None, Query(min_length=1, description="пошук за прізвищем")] = None,
    min_grade: Annotated[float | None, Query(ge=0, le=100, description="мінімальний середній бал")] = None,
    sort_by: Literal["id", "last_name", "average_grade"] = "id",
    order: Literal["asc", "desc"] = "asc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=500)] = 50,
) -> list[Student]:
    return StudentRepository(session).search(
        group_id=group_id,
        last_name=last_name,
        min_grade=min_grade,
        sort_by=sort_by,
        descending=(order == "desc"),
        limit=page_size,
        offset=(page - 1) * page_size,
    )


@app.get(
    "/students/best",
    response_model=StudentResponse,
    tags=["students"],
    summary="Студент із найвищим середнім балом",
)
async def get_best_student(
    session: SessionDep,
    group_id: Annotated[int | None, Query(gt=0)] = None,
) -> Student:
    student = StudentService(session).get_best_student(group_id)
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No students found",
        )
    return student


@app.post(
    "/students/transfer",
    response_model=TransferResponse,
    tags=["students"],
    summary="Масове переведення студентів до іншої групи (транзакція)",
)
async def transfer(data: TransferRequest, session: SessionDep) -> TransferResponse:
    try:
        moved = transfer_students(session, data.student_ids, data.group_id)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    return TransferResponse(moved=moved, group_id=data.group_id)


@app.get(
    "/students/{student_id}",
    response_model=StudentResponse,
    tags=["students"],
)
async def get_student(student_id: int, session: SessionDep) -> Student:
    return get_student_or_404(session, student_id)


@app.post(
    "/students",
    response_model=StudentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["students"],
)
async def create_student(data: StudentCreate, session: SessionDep) -> Student:
    get_group_or_404(session, data.group_id)
    student = Student(**data.model_dump())
    return StudentRepository(session).add(student)


@app.patch(
    "/students/{student_id}",
    response_model=StudentResponse,
    tags=["students"],
    summary="Часткове оновлення студента (бал, група, email ...)",
)
async def update_student(
    student_id: int,
    data: StudentUpdate,
    session: SessionDep,
) -> Student:
    student = get_student_or_404(session, student_id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No fields to update",
        )
    if "group_id" in updates:
        get_group_or_404(session, updates["group_id"])
    return StudentRepository(session).update_fields(student, updates)


@app.delete(
    "/students/{student_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["students"],
)
async def delete_student(student_id: int, session: SessionDep) -> None:
    if not StudentRepository(session).delete(student_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Student not found",
        )


# ----------------------------------------------------------------- groups
@app.get("/groups", response_model=list[GroupResponse], tags=["groups"])
async def get_groups(session: SessionDep) -> list[Group]:
    return GroupRepository(session).get_all()


@app.post(
    "/groups",
    response_model=GroupResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["groups"],
)
async def create_group(data: GroupCreate, session: SessionDep) -> Group:
    return GroupRepository(session).add(data.name)


@app.get(
    "/groups/{group_id}/students",
    response_model=list[StudentResponse],
    tags=["groups"],
)
async def get_group_students(group_id: int, session: SessionDep) -> list[Student]:
    get_group_or_404(session, group_id)
    return StudentRepository(session).search(group_id=group_id, sort_by="last_name")


@app.get(
    "/groups/{group_id}/statistics",
    response_model=GroupStatistics,
    tags=["groups"],
    summary="Кількість студентів, середній бал і найкращий студент групи",
)
async def get_group_statistics(group_id: int, session: SessionDep) -> GroupStatistics:
    group = get_group_or_404(session, group_id)
    return build_group_statistics(session, group)


# ------------------------------------------------- async batch endpoints
async def run_batch(operation: Any) -> list[Any]:
    """Виконує пакетну HTTP-операцію та перетворює помилки на HTTP-статуси."""
    try:
        result: list[Any] = await operation
        return result
    except TimeoutError as error:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Batch operation timed out",
        ) from error
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 404:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Resource not found: {error.request.url.path}",
            ) from error
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Upstream error: HTTP {error.response.status_code}",
        ) from error
    except httpx.RequestError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Upstream request failed",
        ) from error


@app.post(
    "/students/batch",
    response_model=list[StudentResponse],
    tags=["async"],
    summary="Паралельно отримати кількох студентів (Task + gather + Semaphore)",
)
async def batch_students(
    data: BatchStudentsRequest,
    settings: HttpSettingsDep,
) -> list[Any]:
    return await run_batch(
        external_api.fetch_students(data.student_ids, **settings.as_options())
    )


@app.post(
    "/groups/statistics/batch",
    response_model=list[GroupStatistics],
    tags=["async"],
    summary="Паралельно отримати статистику кількох груп",
)
async def batch_group_statistics(
    data: BatchGroupsRequest,
    settings: HttpSettingsDep,
) -> list[Any]:
    return await run_batch(
        external_api.fetch_group_statistics(data.group_ids, **settings.as_options())
    )
