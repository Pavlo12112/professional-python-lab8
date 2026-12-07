"""Асинхронний HTTP-клієнт (HTTPX): Task, gather, timeout, retry, Semaphore."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any

import httpx


def should_retry(error: Exception) -> bool:
    """Повторюємо лише тимчасові збої: мережеві помилки, 5xx та 429.

    Помилки клієнта (404, 422 тощо) повторювати немає сенсу.
    """
    if isinstance(error, httpx.HTTPStatusError):
        status_code = error.response.status_code
        return status_code >= 500 or status_code == 429
    return isinstance(error, httpx.RequestError)


async def fetch_json(
    client: httpx.AsyncClient,
    url: str,
    *,
    attempts: int = 3,
    base_delay: float = 0.5,
) -> Any:
    """GET-запит із retry та exponential backoff (затримка 1x, 2x, 4x ...)."""
    if attempts < 1:
        raise ValueError("attempts must be >= 1")
    for attempt in range(1, attempts + 1):
        try:
            response = await client.get(url)
            response.raise_for_status()
            return response.json()
        except (httpx.RequestError, httpx.HTTPStatusError) as error:
            if attempt == attempts or not should_retry(error):
                raise
            await asyncio.sleep(base_delay * 2 ** (attempt - 1))
    raise RuntimeError("Unexpected retry state")


async def fetch_json_limited(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    url: str,
    *,
    attempts: int = 3,
    base_delay: float = 0.5,
) -> Any:
    """Один запит під захистом Semaphore (обмеження паралелізму)."""
    async with semaphore:
        return await fetch_json(
            client,
            url,
            attempts=attempts,
            base_delay=base_delay,
        )


async def fetch_json_many(
    urls: Sequence[str],
    *,
    base_url: str = "",
    timeout: float = 5.0,
    attempts: int = 3,
    base_delay: float = 0.5,
    concurrency: int = 3,
    total_timeout: float = 10.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[Any]:
    """Паралельно завантажує список URL.

    * httpx.AsyncClient — один клієнт на всі запити, timeout кожного запиту;
    * asyncio.create_task — кожен запит виконується як окрема Task;
    * asyncio.Semaphore — одночасно виконується не більше ``concurrency``;
    * asyncio.gather — очікування всіх Task, порядок результатів збережено;
    * asyncio.wait_for — загальний timeout усієї операції;
    * retry з exponential backoff — усередині fetch_json.
    """
    semaphore = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(
        base_url=base_url,
        timeout=timeout,
        transport=transport,
    ) as client:
        tasks = [
            asyncio.create_task(
                fetch_json_limited(
                    client,
                    semaphore,
                    url,
                    attempts=attempts,
                    base_delay=base_delay,
                )
            )
            for url in urls
        ]
        try:
            results = await asyncio.wait_for(
                asyncio.gather(*tasks),
                timeout=total_timeout,
            )
        except BaseException:
            # При помилці або timeout скасовуємо решту Task і чекаємо їх
            # завершення, щоб не залишати «висячих» задач.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        return list(results)


async def fetch_students(
    student_ids: Sequence[int],
    **options: Any,
) -> list[dict[str, Any]]:
    """Паралельно отримує студентів через REST API (GET /students/{id})."""
    urls = [f"/students/{student_id}" for student_id in student_ids]
    return await fetch_json_many(urls, **options)


async def fetch_group_statistics(
    group_ids: Sequence[int],
    **options: Any,
) -> list[dict[str, Any]]:
    """Паралельно отримує статистику груп (GET /groups/{id}/statistics)."""
    urls = [f"/groups/{group_id}/statistics" for group_id in group_ids]
    return await fetch_json_many(urls, **options)
