"""Unit/integration tests асинхронного HTTP-клієнта (mock зовнішнього сервісу)."""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from student_manager import external_api
from student_manager.external_api import fetch_json_many

pytestmark = pytest.mark.asyncio

BASE = "http://test"


def make_options(handler, **extra):  # type: ignore[no-untyped-def]
    options = {
        "base_url": BASE,
        "transport": httpx.MockTransport(handler),
        "base_delay": 0.0,
    }
    options.update(extra)
    return options


async def test_fetch_many_returns_results_in_request_order() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"path": request.url.path})

    results = await fetch_json_many(["/a", "/b", "/c"], **make_options(handler))

    assert results == [{"path": "/a"}, {"path": "/b"}, {"path": "/c"}]


async def test_retry_succeeds_after_temporary_failures() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"ok": True})

    results = await fetch_json_many(["/x"], attempts=3, **make_options(handler))

    assert results == [{"ok": True}]
    assert calls == 3


async def test_retry_is_exhausted_and_error_is_raised() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503)

    with pytest.raises(httpx.HTTPStatusError):
        await fetch_json_many(["/x"], attempts=3, **make_options(handler))

    assert calls == 3


async def test_client_errors_are_not_retried() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(404)

    with pytest.raises(httpx.HTTPStatusError) as info:
        await fetch_json_many(["/missing"], attempts=3, **make_options(handler))

    assert info.value.response.status_code == 404
    assert calls == 1


async def test_network_errors_are_retried() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise httpx.ConnectError("connection refused")
        return httpx.Response(200, json={"ok": True})

    results = await fetch_json_many(["/x"], attempts=3, **make_options(handler))

    assert results == [{"ok": True}]
    assert calls == 3


async def test_exponential_backoff_delays(monkeypatch: pytest.MonkeyPatch) -> None:
    delays: list[float] = []
    real_sleep = asyncio.sleep

    async def fake_sleep(delay: float) -> None:
        delays.append(delay)
        await real_sleep(0)

    monkeypatch.setattr(external_api.asyncio, "sleep", fake_sleep)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    options = make_options(handler)
    options["base_delay"] = 0.1
    with pytest.raises(httpx.HTTPStatusError):
        await fetch_json_many(["/x"], attempts=3, **options)

    assert delays == pytest.approx([0.1, 0.2])


async def test_semaphore_limits_concurrency() -> None:
    active = 0
    peak = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        return httpx.Response(200, json={"path": request.url.path})

    urls = [f"/item/{i}" for i in range(6)]
    results = await fetch_json_many(urls, concurrency=2, **make_options(handler))

    assert peak == 2
    assert [r["path"] for r in results] == urls


async def test_requests_run_concurrently_not_sequentially() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.1)
        return httpx.Response(200, json={})

    started = time.perf_counter()
    await fetch_json_many(
        [f"/i/{i}" for i in range(5)], concurrency=5, **make_options(handler)
    )
    elapsed = time.perf_counter() - started

    assert elapsed < 0.4  # послідовно було б ≈ 0.5 с


async def test_total_timeout_raises_timeout_error() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(1)
        return httpx.Response(200, json={})

    with pytest.raises(TimeoutError):
        await fetch_json_many(
            ["/slow"], total_timeout=0.05, **make_options(handler)
        )


async def test_first_failure_cancels_remaining_tasks() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/missing":
            return httpx.Response(404)
        await asyncio.sleep(2)
        return httpx.Response(200, json={})

    started = time.perf_counter()
    with pytest.raises(httpx.HTTPStatusError):
        await fetch_json_many(
            ["/slow", "/missing"], concurrency=2, **make_options(handler)
        )

    assert time.perf_counter() - started < 1.0


async def test_invalid_attempts_value() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    with pytest.raises(ValueError):
        await fetch_json_many(["/x"], attempts=0, **make_options(handler))


async def test_fetch_students_builds_urls() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json={"id": 1})

    await external_api.fetch_students([5, 7], **make_options(handler))

    assert sorted(seen) == ["/students/5", "/students/7"]


async def test_fetch_group_statistics_builds_urls() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json={})

    await external_api.fetch_group_statistics([1, 2], **make_options(handler))

    assert sorted(seen) == ["/groups/1/statistics", "/groups/2/statistics"]
