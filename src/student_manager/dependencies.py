"""Залежності FastAPI: сесія БД та налаштування HTTP-клієнта."""

from __future__ import annotations

import os
from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import Request
from sqlalchemy.orm import Session

from student_manager.database import SessionLocal

API_URL_ENV = "STUDENT_MANAGER_API_URL"


def get_session() -> Generator[Session, None, None]:
    """Видає сесію БД на час одного запиту й гарантовано закриває її."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@dataclass
class HttpClientSettings:
    """Налаштування асинхронних HTTP-запитів (timeout, retry, Semaphore)."""

    base_url: str = field(
        default_factory=lambda: os.getenv(API_URL_ENV, "http://127.0.0.1:8000")
    )
    timeout: float = 5.0          # timeout одного HTTP-запиту
    attempts: int = 3             # кількість спроб (retry)
    base_delay: float = 0.5       # початкова затримка exponential backoff
    concurrency: int = 3          # ліміт одночасних запитів (Semaphore)
    total_timeout: float = 10.0   # загальний timeout усієї пакетної операції
    transport: httpx.AsyncBaseTransport | None = None  # для тестів/mock

    def as_options(self) -> dict[str, Any]:
        return {
            "base_url": self.base_url,
            "timeout": self.timeout,
            "attempts": self.attempts,
            "base_delay": self.base_delay,
            "concurrency": self.concurrency,
            "total_timeout": self.total_timeout,
            "transport": self.transport,
        }


def get_http_settings(request: Request) -> HttpClientSettings:
    """Налаштування беруться зі стану застосунку (app.state)."""
    settings: HttpClientSettings = request.app.state.http_settings
    return settings
