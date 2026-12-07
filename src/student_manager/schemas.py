"""Pydantic-схеми REST API: валідація запитів та формат відповідей."""

from typing import Annotated, Self

from pydantic import BaseModel, Field, model_validator

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"

PositiveId = Annotated[int, Field(gt=0)]


class StudentCreate(BaseModel):
    """Тіло запиту POST /students."""

    first_name: str = Field(min_length=2, max_length=100)
    last_name: str = Field(min_length=2, max_length=100)
    group_id: int = Field(gt=0)
    average_grade: float = Field(ge=0, le=100)
    email: str | None = Field(
        default=None,
        max_length=255,
        pattern=EMAIL_PATTERN,
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "first_name": "Anna",
                    "last_name": "Koval",
                    "group_id": 1,
                    "average_grade": 91.5,
                    "email": "anna.koval@example.com",
                }
            ]
        }
    }


class StudentUpdate(BaseModel):
    """Тіло запиту PATCH /students/{id}: передаються лише змінювані поля."""

    first_name: str | None = Field(default=None, min_length=2, max_length=100)
    last_name: str | None = Field(default=None, min_length=2, max_length=100)
    group_id: int | None = Field(default=None, gt=0)
    average_grade: float | None = Field(default=None, ge=0, le=100)
    email: str | None = Field(
        default=None,
        max_length=255,
        pattern=EMAIL_PATTERN,
    )

    @model_validator(mode="after")
    def reject_null_for_required_fields(self) -> Self:
        """Обов'язкові поля можна змінити, але не можна скинути в null."""
        required = ("first_name", "last_name", "group_id", "average_grade")
        for name in required:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self

    model_config = {
        "json_schema_extra": {"examples": [{"average_grade": 95.0}]}
    }


class StudentResponse(BaseModel):
    id: int
    first_name: str
    last_name: str
    group_id: int
    average_grade: float
    email: str | None = None

    model_config = {"from_attributes": True}


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)


class GroupResponse(BaseModel):
    id: int
    name: str

    model_config = {"from_attributes": True}


class GroupStatistics(BaseModel):
    group_id: int
    group_name: str
    students_count: int
    average_grade: float
    best_student: StudentResponse | None = None


class TransferRequest(BaseModel):
    """Масове переведення студентів до іншої групи (транзакція)."""

    student_ids: list[PositiveId] = Field(min_length=1)
    group_id: int = Field(gt=0)


class TransferResponse(BaseModel):
    moved: int
    group_id: int


class BatchStudentsRequest(BaseModel):
    student_ids: list[PositiveId] = Field(min_length=1, max_length=100)


class BatchGroupsRequest(BaseModel):
    group_ids: list[PositiveId] = Field(min_length=1, max_length=100)
