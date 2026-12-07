# Student Manager

> Версія 0.8.0 (лабораторна №8): додано асинхронний REST API на FastAPI. Розділ про API — нижче.

Лабораторна робота №7 «Робота з базами даних у Python» (варіант 1 — система обліку студентів).
Проєкт продовжує Lab_01 та додає persistence layer: SQLite, SQLAlchemy ORM, Repository Pattern,
Python DB-API, транзакції, міграції Alembic та integration tests.

## Архітектура

```
main.py → Service Layer → Repository → SQLAlchemy ORM / DB-API → SQLite
```

## Структура

```
student_manager/
├── pyproject.toml
├── alembic.ini
├── migrations/              # Alembic (0001 — схема, 0002 — email)
├── src/student_manager/
│   ├── database.py          # engine, SessionLocal, PRAGMA foreign_keys
│   ├── models.py            # Group, Student (ORM)
│   ├── repositories.py      # GroupRepository, StudentRepository
│   ├── services.py          # StudentService, transfer_students (транзакція)
│   ├── db_api.py            # sqlite3 DB-API: параметризований пошук, транзакція
│   └── main.py              # консольний застосунок
└── tests/                   # integration tests (окрема тестова БД)
```

## Встановлення (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
```

## Підготовка бази даних (міграції)

```powershell
alembic upgrade head      # створює таблиці groups і students (+ email)
alembic current           # поточна версія міграції
alembic downgrade 0001    # відкат міграції email
```

## Запуск

```powershell
student-manager demo                      # повний демонстраційний сценарій
student-manager list
student-manager add Anna Koval PI-21 91.5 --email anna@example.com
student-manager find-name Koval
student-manager find-group PI-21
student-manager find-group-dbapi PI-21    # пошук через DB-API (параметризований запит)
student-manager average PI-21
student-manager best
student-manager report                    # AVG + GROUP BY
student-manager set-grade 1 95
student-manager transfer PI-22 1 2        # транзакція: commit/rollback
student-manager delete 3
```

Інший файл БД: змінна середовища `STUDENT_MANAGER_DB_URL`
(наприклад `$env:STUDENT_MANAGER_DB_URL="sqlite:///other.db"`).

## Тести

```powershell
pytest -v
```

Тести використовують окремі тестові БД (SQLite у пам'яті та файл у `tmp_path`),
робоча `students.db` не зачіпається.


---

## Лабораторна №8. REST API (FastAPI) та асинхронне програмування

Архітектура:

```
HTTP Client → FastAPI (api.py) → Pydantic (schemas.py) → Service Layer → Repository Layer → SQLite
```

Нові модулі: `api.py` (endpoints), `schemas.py` (Pydantic), `dependencies.py` (сесія БД, налаштування HTTP),
`external_api.py` (HTTPX: Task, gather, Semaphore, timeout, retry з exponential backoff).

### Встановлення та запуск (PowerShell)

```powershell
python -m pip install -e ".[test]"
alembic upgrade head
student-manager serve            # або: uvicorn student_manager.api:app --reload
```

Swagger UI: <http://127.0.0.1:8000/docs>, ReDoc: <http://127.0.0.1:8000/redoc>.

### Endpoints

| Метод | URL | Призначення | Коди |
|-------|-----|-------------|------|
| GET | `/students` | список; query: `group_id`, `last_name`, `min_grade`, `sort_by`, `order`, `page`, `page_size` | 200, 422 |
| GET | `/students/search` | синонім `GET /students` | 200, 422 |
| GET | `/students/best` | найкращий студент (query `group_id`) | 200, 404 |
| GET | `/students/{id}` | студент за id | 200, 404 |
| POST | `/students` | створення | 201, 404, 409, 422 |
| PATCH | `/students/{id}` | часткове оновлення (бал, група, email) | 200, 400, 404, 409, 422 |
| DELETE | `/students/{id}` | видалення | 204, 404 |
| POST | `/students/transfer` | масове переведення (транзакція) | 200, 404, 422 |
| GET/POST | `/groups` | список / створення груп | 200 / 201, 409 |
| GET | `/groups/{id}/students` | студенти групи | 200, 404 |
| GET | `/groups/{id}/statistics` | кількість, середній бал, найкращий студент | 200, 404 |
| POST | `/students/batch` | паралельно отримати кількох студентів | 200, 404, 502, 504 |
| POST | `/groups/statistics/batch` | паралельно отримати статистику груп | 200, 404, 502, 504 |

Batch-endpoints звертаються до цього ж API через `httpx.AsyncClient` (адреса — змінна середовища
`STUDENT_MANAGER_API_URL`, за замовчуванням `http://127.0.0.1:8000`).

### Приклади запитів (PowerShell)

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8000/groups -ContentType "application/json" -Body '{"name":"PI-21"}'
Invoke-RestMethod -Method Post http://127.0.0.1:8000/students -ContentType "application/json" `
  -Body '{"first_name":"Anna","last_name":"Koval","group_id":1,"average_grade":91.5}'
Invoke-RestMethod "http://127.0.0.1:8000/students?group_id=1&sort_by=average_grade&order=desc"
Invoke-RestMethod -Method Patch http://127.0.0.1:8000/students/1 -ContentType "application/json" -Body '{"average_grade":95}'
Invoke-RestMethod http://127.0.0.1:8000/groups/1/statistics
Invoke-RestMethod -Method Post http://127.0.0.1:8000/groups/statistics/batch -ContentType "application/json" -Body '{"group_ids":[1,2]}'
Invoke-RestMethod -Method Delete http://127.0.0.1:8000/students/1
```

### Тести

```powershell
pytest -v
```

API tests працюють на окремій тестовій БД (файл у `tmp_path`); зовнішній HTTP-сервіс підміняється
`httpx.MockTransport`, а внутрішні запити batch-endpoints — `httpx.ASGITransport`.
