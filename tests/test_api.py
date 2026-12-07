"""API tests: REST endpoints через TestClient (окрема тестова БД)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import create_group, create_student


# ------------------------------------------------------------------ system
def test_root(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {"message": "API is running"}


def test_docs_and_openapi_are_available(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200

    schema = client.get("/openapi.json").json()
    assert "get" in schema["paths"]["/students"]
    assert "post" in schema["paths"]["/students"]
    assert "patch" in schema["paths"]["/students/{student_id}"]
    assert "delete" in schema["paths"]["/students/{student_id}"]
    assert "get" in schema["paths"]["/groups/{group_id}/statistics"]


# ------------------------------------------------------------------ create
def test_create_student(client: TestClient) -> None:
    group = create_group(client)

    response = client.post(
        "/students",
        json={
            "first_name": "Anna",
            "last_name": "Koval",
            "group_id": group["id"],
            "average_grade": 91.5,
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["id"] > 0
    assert data["first_name"] == "Anna"
    assert data["last_name"] == "Koval"
    assert data["group_id"] == group["id"]
    assert data["average_grade"] == 91.5
    assert data["email"] is None


def test_create_student_with_email(client: TestClient) -> None:
    group = create_group(client)

    student = create_student(client, group["id"], email="anna@example.com")

    assert student["email"] == "anna@example.com"


def test_create_student_unknown_group(client: TestClient) -> None:
    response = client.post(
        "/students",
        json={
            "first_name": "Anna",
            "last_name": "Koval",
            "group_id": 999,
            "average_grade": 91.5,
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Group not found"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("average_grade", 150),
        ("average_grade", -1),
        ("first_name", "A"),
        ("last_name", "K"),
        ("group_id", 0),
        ("email", "not-an-email"),
    ],
)
def test_validation_rejects_invalid_values(
    client: TestClient, field: str, value: Any
) -> None:
    group = create_group(client)
    payload = {
        "first_name": "Anna",
        "last_name": "Koval",
        "group_id": group["id"],
        "average_grade": 91.5,
    }
    payload[field] = value

    response = client.post("/students", json=payload)

    assert response.status_code == 422


def test_validation_rejects_missing_field(client: TestClient) -> None:
    group = create_group(client)

    response = client.post(
        "/students",
        json={"first_name": "Anna", "group_id": group["id"], "average_grade": 90},
    )

    assert response.status_code == 422


def test_duplicate_email_returns_conflict(client: TestClient) -> None:
    group = create_group(client)
    create_student(client, group["id"], email="same@example.com")

    response = client.post(
        "/students",
        json={
            "first_name": "Oleh",
            "last_name": "Melnyk",
            "group_id": group["id"],
            "average_grade": 84.0,
            "email": "same@example.com",
        },
    )

    assert response.status_code == 409


# -------------------------------------------------------------------- read
def test_get_student(client: TestClient) -> None:
    group = create_group(client)
    student = create_student(client, group["id"])

    response = client.get(f"/students/{student['id']}")

    assert response.status_code == 200
    assert response.json() == student


def test_get_student_not_found(client: TestClient) -> None:
    response = client.get("/students/999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Student not found"


def test_get_student_with_invalid_id_type(client: TestClient) -> None:
    assert client.get("/students/abc").status_code == 422


def test_list_students_empty(client: TestClient) -> None:
    response = client.get("/students")

    assert response.status_code == 200
    assert response.json() == []


def _seed_three(client: TestClient) -> tuple[dict[str, Any], dict[str, Any]]:
    pi21 = create_group(client, "PI-21")
    pi22 = create_group(client, "PI-22")
    create_student(client, pi21["id"], "Anna", "Koval", 91.5)
    create_student(client, pi21["id"], "Oleh", "Melnyk", 84.0)
    create_student(client, pi22["id"], "Iryna", "Bondar", 95.2)
    return pi21, pi22


def test_list_students_ordered_by_id(client: TestClient) -> None:
    _seed_three(client)

    students = client.get("/students").json()

    assert [s["last_name"] for s in students] == ["Koval", "Melnyk", "Bondar"]


def test_filter_by_group(client: TestClient) -> None:
    pi21, pi22 = _seed_three(client)

    first = client.get("/students", params={"group_id": pi21["id"]}).json()
    second = client.get("/students", params={"group_id": pi22["id"]}).json()

    assert {s["last_name"] for s in first} == {"Koval", "Melnyk"}
    assert [s["last_name"] for s in second] == ["Bondar"]


def test_search_by_last_name_is_case_insensitive(client: TestClient) -> None:
    _seed_three(client)

    found = client.get("/students", params={"last_name": "koval"}).json()

    assert [s["first_name"] for s in found] == ["Anna"]


def test_search_by_cyrillic_last_name(client: TestClient) -> None:
    group = create_group(client)
    create_student(client, group["id"], "Іван", "Ковальчук", 80.0)

    found = client.get("/students", params={"last_name": "ковальчук"}).json()

    assert [s["last_name"] for s in found] == ["Ковальчук"]


def test_filter_by_min_grade(client: TestClient) -> None:
    _seed_three(client)

    found = client.get("/students", params={"min_grade": 90}).json()

    assert {s["last_name"] for s in found} == {"Koval", "Bondar"}


def test_sorting_by_grade_descending(client: TestClient) -> None:
    _seed_three(client)

    students = client.get(
        "/students", params={"sort_by": "average_grade", "order": "desc"}
    ).json()

    grades = [s["average_grade"] for s in students]
    assert grades == sorted(grades, reverse=True)


def test_invalid_sort_field_is_rejected(client: TestClient) -> None:
    assert client.get("/students", params={"sort_by": "password"}).status_code == 422


def test_pagination(client: TestClient) -> None:
    _seed_three(client)

    first = client.get("/students", params={"page": 1, "page_size": 2}).json()
    second = client.get("/students", params={"page": 2, "page_size": 2}).json()

    assert len(first) == 2
    assert [s["last_name"] for s in second] == ["Bondar"]


def test_pagination_rejects_page_zero(client: TestClient) -> None:
    assert client.get("/students", params={"page": 0}).status_code == 422


def test_search_route_with_several_query_parameters(client: TestClient) -> None:
    pi21, _ = _seed_three(client)

    response = client.get(
        "/students/search", params={"group_id": pi21["id"], "min_grade": 85}
    )

    assert response.status_code == 200
    assert [s["last_name"] for s in response.json()] == ["Koval"]


def test_best_student(client: TestClient) -> None:
    pi21, _ = _seed_three(client)

    overall = client.get("/students/best").json()
    in_group = client.get("/students/best", params={"group_id": pi21["id"]}).json()

    assert overall["last_name"] == "Bondar"
    assert in_group["last_name"] == "Koval"


def test_best_student_when_no_students(client: TestClient) -> None:
    assert client.get("/students/best").status_code == 404


# ------------------------------------------------------------------ update
def test_patch_grade(client: TestClient) -> None:
    group = create_group(client)
    student = create_student(client, group["id"])

    response = client.patch(
        f"/students/{student['id']}", json={"average_grade": 95.0}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["average_grade"] == 95.0
    assert data["first_name"] == "Anna"  # інші поля не змінились


def test_patch_moves_student_to_other_group(client: TestClient) -> None:
    pi21, pi22 = _seed_three(client)
    student = client.get("/students", params={"group_id": pi21["id"]}).json()[0]

    response = client.patch(
        f"/students/{student['id']}", json={"group_id": pi22["id"]}
    )

    assert response.status_code == 200
    assert response.json()["group_id"] == pi22["id"]


def test_patch_unknown_group(client: TestClient) -> None:
    group = create_group(client)
    student = create_student(client, group["id"])

    response = client.patch(f"/students/{student['id']}", json={"group_id": 999})

    assert response.status_code == 404
    assert response.json()["detail"] == "Group not found"


def test_patch_rejects_null_for_required_field(client: TestClient) -> None:
    group = create_group(client)
    student = create_student(client, group["id"])

    response = client.patch(f"/students/{student['id']}", json={"first_name": None})

    assert response.status_code == 422


def test_patch_rejects_invalid_grade(client: TestClient) -> None:
    group = create_group(client)
    student = create_student(client, group["id"])

    response = client.patch(
        f"/students/{student['id']}", json={"average_grade": 101}
    )

    assert response.status_code == 422


def test_patch_with_empty_body(client: TestClient) -> None:
    group = create_group(client)
    student = create_student(client, group["id"])

    response = client.patch(f"/students/{student['id']}", json={})

    assert response.status_code == 400


def test_patch_not_found(client: TestClient) -> None:
    response = client.patch("/students/999", json={"average_grade": 50})

    assert response.status_code == 404


def test_patch_duplicate_email_returns_conflict(client: TestClient) -> None:
    group = create_group(client)
    create_student(client, group["id"], "Anna", "Koval", email="a@example.com")
    other = create_student(client, group["id"], "Oleh", "Melnyk")

    response = client.patch(
        f"/students/{other['id']}", json={"email": "a@example.com"}
    )

    assert response.status_code == 409


# ------------------------------------------------------------------ delete
def test_delete_student(client: TestClient) -> None:
    group = create_group(client)
    student = create_student(client, group["id"])

    response = client.delete(f"/students/{student['id']}")

    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/students/{student['id']}").status_code == 404


def test_delete_student_not_found(client: TestClient) -> None:
    assert client.delete("/students/999").status_code == 404


# ------------------------------------------------------------------ groups
def test_create_group(client: TestClient) -> None:
    response = client.post("/groups", json={"name": "PI-21"})

    assert response.status_code == 201
    assert response.json()["name"] == "PI-21"


def test_duplicate_group_returns_conflict(client: TestClient) -> None:
    create_group(client, "PI-21")

    response = client.post("/groups", json={"name": "PI-21"})

    assert response.status_code == 409


def test_list_groups_sorted_by_name(client: TestClient) -> None:
    create_group(client, "PI-22")
    create_group(client, "PI-21")

    groups = client.get("/groups").json()

    assert [g["name"] for g in groups] == ["PI-21", "PI-22"]


def test_group_students_sorted_by_last_name(client: TestClient) -> None:
    pi21, _ = _seed_three(client)

    response = client.get(f"/groups/{pi21['id']}/students")

    assert response.status_code == 200
    assert [s["last_name"] for s in response.json()] == ["Koval", "Melnyk"]


def test_group_students_unknown_group(client: TestClient) -> None:
    assert client.get("/groups/999/students").status_code == 404


def test_group_statistics(client: TestClient) -> None:
    pi21, _ = _seed_three(client)

    response = client.get(f"/groups/{pi21['id']}/statistics")

    assert response.status_code == 200
    data = response.json()
    assert data["group_name"] == "PI-21"
    assert data["students_count"] == 2
    assert data["average_grade"] == 87.75
    assert data["best_student"]["last_name"] == "Koval"


def test_statistics_of_empty_group(client: TestClient) -> None:
    group = create_group(client, "EMPTY")

    data = client.get(f"/groups/{group['id']}/statistics").json()

    assert data["students_count"] == 0
    assert data["average_grade"] == 0.0
    assert data["best_student"] is None


def test_statistics_unknown_group(client: TestClient) -> None:
    assert client.get("/groups/999/statistics").status_code == 404


# ---------------------------------------------------------------- transfer
def test_transfer_students(client: TestClient) -> None:
    pi21, pi22 = _seed_three(client)
    ids = [s["id"] for s in client.get("/students", params={"group_id": pi21["id"]}).json()]

    response = client.post(
        "/students/transfer", json={"student_ids": ids, "group_id": pi22["id"]}
    )

    assert response.status_code == 200
    assert response.json() == {"moved": 2, "group_id": pi22["id"]}
    assert len(client.get("/students", params={"group_id": pi22["id"]}).json()) == 3


def test_transfer_rolls_back_when_student_is_missing(client: TestClient) -> None:
    pi21, pi22 = _seed_three(client)
    first = client.get("/students", params={"group_id": pi21["id"]}).json()[0]

    response = client.post(
        "/students/transfer",
        json={"student_ids": [first["id"], 999999], "group_id": pi22["id"]},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Student not found"
    unchanged = client.get(f"/students/{first['id']}").json()
    assert unchanged["group_id"] == pi21["id"]


def test_transfer_to_unknown_group(client: TestClient) -> None:
    pi21, _ = _seed_three(client)
    first = client.get("/students", params={"group_id": pi21["id"]}).json()[0]

    response = client.post(
        "/students/transfer", json={"student_ids": [first["id"]], "group_id": 999}
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Group not found"


def test_transfer_requires_student_ids(client: TestClient) -> None:
    response = client.post("/students/transfer", json={"student_ids": [], "group_id": 1})

    assert response.status_code == 422
