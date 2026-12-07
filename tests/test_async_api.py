"""Асинхронні API tests: httpx.AsyncClient + ASGITransport + batch endpoints."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

from student_manager.api import app
from student_manager.dependencies import HttpClientSettings

pytestmark = pytest.mark.asyncio


def async_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    )


async def make_group(client: httpx.AsyncClient, name: str) -> dict[str, Any]:
    response = await client.post("/groups", json={"name": name})
    assert response.status_code == 201
    data: dict[str, Any] = response.json()
    return data


async def make_student(
    client: httpx.AsyncClient,
    group_id: int,
    first_name: str,
    last_name: str,
    grade: float,
) -> dict[str, Any]:
    response = await client.post(
        "/students",
        json={
            "first_name": first_name,
            "last_name": last_name,
            "group_id": group_id,
            "average_grade": grade,
        },
    )
    assert response.status_code == 201
    data: dict[str, Any] = response.json()
    return data


async def test_async_root(api_overrides: HttpClientSettings) -> None:
    async with async_client() as client:
        response = await client.get("/")

    assert response.status_code == 200
    assert response.json()["message"] == "API is running"


async def test_async_create_and_get_student(api_overrides: HttpClientSettings) -> None:
    async with async_client() as client:
        group = await make_group(client, "PI-21")
        student = await make_student(client, group["id"], "Anna", "Koval", 91.5)
        response = await client.get(f"/students/{student['id']}")

    assert response.status_code == 200
    assert response.json()["last_name"] == "Koval"


async def test_async_invalid_grade_returns_422(api_overrides: HttpClientSettings) -> None:
    async with async_client() as client:
        group = await make_group(client, "PI-21")
        response = await client.post(
            "/students",
            json={
                "first_name": "Anna",
                "last_name": "Koval",
                "group_id": group["id"],
                "average_grade": 150,
            },
        )

    assert response.status_code == 422


async def test_batch_students_keeps_request_order(api_overrides: HttpClientSettings) -> None:
    async with async_client() as client:
        group = await make_group(client, "PI-21")
        anna = await make_student(client, group["id"], "Anna", "Koval", 91.5)
        oleh = await make_student(client, group["id"], "Oleh", "Melnyk", 84.0)
        iryna = await make_student(client, group["id"], "Iryna", "Bondar", 95.2)

        response = await client.post(
            "/students/batch",
            json={"student_ids": [iryna["id"], anna["id"], oleh["id"]]},
        )

    assert response.status_code == 200
    assert [s["last_name"] for s in response.json()] == ["Bondar", "Koval", "Melnyk"]


async def test_batch_students_not_found(api_overrides: HttpClientSettings) -> None:
    async with async_client() as client:
        group = await make_group(client, "PI-21")
        anna = await make_student(client, group["id"], "Anna", "Koval", 91.5)

        response = await client.post(
            "/students/batch", json={"student_ids": [anna["id"], 999]}
        )

    assert response.status_code == 404


async def test_batch_group_statistics(api_overrides: HttpClientSettings) -> None:
    async with async_client() as client:
        pi21 = await make_group(client, "PI-21")
        pi22 = await make_group(client, "PI-22")
        await make_student(client, pi21["id"], "Anna", "Koval", 91.5)
        await make_student(client, pi21["id"], "Oleh", "Melnyk", 84.0)
        await make_student(client, pi22["id"], "Iryna", "Bondar", 95.2)

        response = await client.post(
            "/groups/statistics/batch",
            json={"group_ids": [pi22["id"], pi21["id"]]},
        )

    assert response.status_code == 200
    data = response.json()
    assert [item["group_name"] for item in data] == ["PI-22", "PI-21"]
    assert data[0]["students_count"] == 1
    assert data[1]["students_count"] == 2
    assert data[1]["average_grade"] == 87.75


async def test_batch_requires_non_empty_list(api_overrides: HttpClientSettings) -> None:
    async with async_client() as client:
        response = await client.post("/students/batch", json={"student_ids": []})

    assert response.status_code == 422


async def test_batch_returns_502_when_upstream_keeps_failing(
    api_overrides: HttpClientSettings,
) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503)

    api_overrides.transport = httpx.MockTransport(handler)
    async with async_client() as client:
        response = await client.post("/students/batch", json={"student_ids": [1]})

    assert response.status_code == 502
    assert calls == api_overrides.attempts  # retry виконано всі спроби


async def test_batch_returns_502_on_network_error(
    api_overrides: HttpClientSettings,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    api_overrides.transport = httpx.MockTransport(handler)
    async with async_client() as client:
        response = await client.post("/students/batch", json={"student_ids": [1]})

    assert response.status_code == 502


async def test_batch_returns_504_on_timeout(api_overrides: HttpClientSettings) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(1)
        return httpx.Response(200, json={})

    api_overrides.transport = httpx.MockTransport(handler)
    api_overrides.total_timeout = 0.05
    async with async_client() as client:
        response = await client.post("/students/batch", json={"student_ids": [1]})

    assert response.status_code == 504
    assert response.json()["detail"] == "Batch operation timed out"
