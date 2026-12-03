# FastAPI and SQLAlchemy Lab: Implementation Record

## Purpose and scope

This document records the standalone asynchronous FastAPI, SQLAlchemy 2.0,
and MySQL lab added to the NetPulse repository. The lab demonstrates relational
device and alert storage, transaction boundaries, eager relationship loading,
duplicate handling, and integration testing.

The lab lives in `Fastapi/`. It does not replace or alter the production-style
NetPulse application under `app/`, its synchronous SQLAlchemy/MySQL repository,
its Alembic migrations, or the React frontend. The lab has its own dependencies,
database URL, models, API, and tests.

For a quick installation and run-through, see [the Fastapi lab README](../Fastapi/README.md).

## What was added

| File | Purpose |
| --- | --- |
| [`Fastapi/fastapi_sqlalchemy_lab.py`](../Fastapi/fastapi_sqlalchemy_lab.py) | Async engine, SQLAlchemy models, Pydantic schemas, application lifespan, database-session dependency, and three API routes. |
| [`Fastapi/test_fastapi_sqlalchemy.py`](../Fastapi/test_fastapi_sqlalchemy.py) | Four async HTTP integration tests using HTTPX and isolated SQLite databases by default. |
| [`Fastapi/requirements.txt`](../Fastapi/requirements.txt) | Dependencies isolated to the lab: FastAPI, Uvicorn, SQLAlchemy asyncio, SQLite/MySQL async drivers, cryptography, pytest, and HTTPX. |
| [`Fastapi/README.md`](../Fastapi/README.md) | Hands-on setup, SQLite/MySQL startup, curl examples, SQLAlchemy quick reference, troubleshooting, and experiments. |

The folder is capitalized `Fastapi` in the repository. Commands below assume
they are run from the repository root and use that capitalization.

## Design and request flow

The default connection URL is
`sqlite+aiosqlite:///./netpulse_lab.db`. Setting `DATABASE_URL` switches the
application to another supported async SQLAlchemy database, including MySQL
through `aiomysql`. MySQL connections enable pre-ping and recycle pooled
connections periodically.

At startup, the FastAPI lifespan creates mapped tables with
`Base.metadata.create_all`; at shutdown it disposes the async engine. Each
request receives its own `AsyncSession` from `get_db`. The dependency rolls the
session back if request processing raises an exception, and the session
context closes it when the request ends. Session configuration uses
`expire_on_commit=False` so loaded attributes remain available after commits.

Create and status-change operations wrap their writes in
`async with db.begin()`. The device and its alert are committed or rolled back
as one unit. Reads use explicit SQLAlchemy 2.0 `select()` statements. Device
queries eager-load alerts with `selectinload`, preventing implicit async
relationship loads while FastAPI serializes response models.

## Database model

### `DeviceNode`

- `id`: auto-incrementing integer primary key.
- `hostname`: required, unique string, maximum 128 characters.
- `ip_address`: required string, maximum 45 characters, indexed.
- `status`: required string, defaults to `ACTIVE`.
- `created_at`: server-generated timestamp.
- `alerts`: one-to-many relationship to `AlertEvent`, with delete-orphan
  cascading.

### `AlertEvent`

- `id`: auto-incrementing integer primary key.
- `device_id`: required foreign key to `device_nodes.id`, configured with
  `ON DELETE CASCADE`.
- `severity`: required string, defaults to `INFO`.
- `message`: optional string, maximum 512 characters.

Pydantic response models use `ConfigDict(from_attributes=True)` to serialize
ORM instances. `DeviceCreate` validates hostname length and IP-address field
length; it does not perform semantic IP-address validation.

## HTTP API

| Method and path | Behavior | Success response |
| --- | --- | --- |
| `POST /devices` | Creates a device and its initial `INFO` alert atomically. Duplicate hostname is translated to `409 Conflict`. | `201 Created`, `DeviceRead` including alerts. |
| `GET /devices` | Lists devices in ascending ID order with alerts eagerly loaded. | `200 OK`, list of `DeviceRead`. |
| `PATCH /devices/{device_id}/status?new_status=...` | Updates the status and adds a `WARNING` audit alert in one transaction. Missing device returns `404 Not Found`. | `200 OK`, updated `DeviceRead`. |

Example request sequence:

```sh
curl -X POST http://127.0.0.1:8000/devices \
  -H "Content-Type: application/json" \
  -d '{"hostname":"edge-sw-01","ip_address":"192.168.10.1"}'

# Repeating the same hostname returns 409 Conflict.
curl -X POST http://127.0.0.1:8000/devices \
  -H "Content-Type: application/json" \
  -d '{"hostname":"edge-sw-01","ip_address":"192.168.10.1"}'

curl -X PATCH "http://127.0.0.1:8000/devices/1/status?new_status=MAINTENANCE"
curl http://127.0.0.1:8000/devices
```

The route set intentionally demonstrates create, list, and status update. It
does not currently expose a delete endpoint, authentication, pagination, or
advanced status/IP validation.

## Async behavior and implementation notes

The initial alert is assigned to the new `DeviceNode` before the insert is
flushed. Appending to an unloaded relationship on a persistent object can
trigger a lazy database read; in async SQLAlchemy that can fail with
`MissingGreenlet`. The initial relationship is therefore constructed as part
of the new object.

The status route selects the device with its alerts already loaded, updates the
status, and appends the warning alert before the transaction commits. The
returned object can then be serialized without an implicit database request.

The duplicate-hostname handler catches SQLAlchemy `IntegrityError` and returns
HTTP 409. The transaction context rolls back the failed insert, so no orphaned
alert is committed.

## Setup and execution

### Install dependencies

Create the repository virtual environment and install the lab-only dependency
file:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r Fastapi/requirements.txt
```

Windows PowerShell activation:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r Fastapi/requirements.txt
```

`cryptography` is included to support MySQL 8 authentication mechanisms such
as `caching_sha2_password` with `aiomysql`.

### Run with SQLite

From the repository root, start the app:

```sh
.venv/bin/uvicorn fastapi_sqlalchemy_lab:app --app-dir Fastapi --reload
```

Without an explicit `DATABASE_URL`, the app uses the local file
`netpulse_lab.db`. Tables are created automatically when the app starts. Open
the interactive API page at <http://127.0.0.1:8000/docs> or the generated
contract at <http://127.0.0.1:8000/openapi.json>.

### Run with MySQL

One option for a local lab database is MySQL 8 in Docker:

```sh
docker run -d \
  --name netpulse-mysql \
  -e MYSQL_ROOT_PASSWORD=rootpass \
  -e MYSQL_DATABASE=netpulse_db \
  -e MYSQL_USER=netpulse_user \
  -e MYSQL_PASSWORD=netpulse_pass \
  -p 3306:3306 \
  mysql:8.0 --character-set-server=utf8mb4 --collation-server=utf8mb4_unicode_ci
```

Configure the async URL and launch Uvicorn:

```sh
export DATABASE_URL="mysql+aiomysql://netpulse_user:netpulse_pass@127.0.0.1:3306/netpulse_db?charset=utf8mb4"
.venv/bin/uvicorn fastapi_sqlalchemy_lab:app --app-dir Fastapi --host 127.0.0.1 --port 8000 --reload
```

These credentials are examples for a local learning environment only. Use
secret-managed, environment-specific credentials outside the lab. For a live
MySQL test run, configure `TEST_DATABASE_URL` separately from `DATABASE_URL`.

## Tests and verification

Run the integration suite from the repository root:

```sh
.venv/bin/python -m pytest -q Fastapi/test_fastapi_sqlalchemy.py
```

The fixture defaults to a temporary SQLite file for each test. It creates the
schema before the test and drops it afterward. The HTTP client overrides
`get_db`, opens a fresh session per request, and removes the dependency override
when the client fixture ends.

The suite covers:

1. Device creation and its initial alert (`201`).
2. Duplicate hostname conflict (`409`) and atomic rollback of the duplicate.
3. Status update, appended warning alert, and device listing.
4. Status update for an unknown device (`404`).

Verification performed during implementation: all four tests passed against
SQLite, editor diagnostics reported no errors in the app or test files, and
`GET /openapi.json` returned HTTP 200 while the server was running. Pytest
emitted a non-blocking `pytest-asyncio` warning because the default asynchronous
fixture loop scope is not explicitly configured. The MySQL setup is documented,
but no live MySQL server was used for this verification.

To run tests against MySQL, use a dedicated test database. The test fixture
drops and recreates the mapped tables, so do not point `TEST_DATABASE_URL` at a
database containing data you need to keep:

```sh
export TEST_DATABASE_URL="mysql+aiomysql://netpulse_user:netpulse_pass@127.0.0.1:3306/netpulse_test_db?charset=utf8mb4"
.venv/bin/python -m pytest -q Fastapi/test_fastapi_sqlalchemy.py
```

## SQLAlchemy quick reference

The lab uses the async `aiomysql` URL by default when configured for MySQL.
Other SQLAlchemy MySQL driver forms are:

| Mode | Driver | URL prefix |
| --- | --- | --- |
| Async | `aiomysql` | `mysql+aiomysql://` |
| Async alternative | `asyncmy` | `mysql+asyncmy://` |
| Synchronous | `PyMySQL` | `mysql+pymysql://` |

`asyncmy` and `PyMySQL` are not installed by the lab-specific requirements.
For async ORM code, use typed `Mapped[]` declarations and explicit SQL
statements rather than legacy `session.query()` calls. A typical read with
eager relationships looks like:

```python
stmt = (
    select(DeviceNode)
    .options(selectinload(DeviceNode.alerts))
    .where(DeviceNode.status == "ACTIVE")
    .order_by(DeviceNode.id.desc())
    .offset(0)
    .limit(50)
)
nodes = (await session.execute(stmt)).scalars().all()
```

Use `async with session.begin()` to group related writes. `await session.flush()`
makes generated values such as a new primary key available before commit.
`select()`, `update()`, and `delete()` are the SQLAlchemy 2.0 statement forms.

## Troubleshooting and learning exercises

| Symptom | Likely cause | Response |
| --- | --- | --- |
| `MissingGreenlet` while building a response | A relationship or expired attribute attempted implicit IO. | Keep `expire_on_commit=False` and eager-load relationships with `selectinload`. |
| MySQL reports that the server has gone away | A pooled connection expired while idle. | Use `pool_pre_ping=True` and `pool_recycle=1800`. |
| `cryptography` required for authentication | MySQL 8 is using a modern password authentication plugin. | Install the lab requirements in the active virtual environment. |
| MySQL rejects an unbounded `VARCHAR` | A string column has no explicit length. | Give each `String` column a size, as these models do. |

Two suggested experiments:

1. Change `expire_on_commit=False` to `True` in `AsyncSessionLocal` and inspect
   attribute access after a transaction commits.
2. Remove `.options(selectinload(DeviceNode.alerts))` from `list_devices` and
   observe why eager loading is needed when nested response models serialize
   alerts in async mode.

## Relationship to the main NetPulse app

The main app remains the deployable project entry point (`app.main:app`). It
uses the repository and service layers described in the root README and its
existing Alembic migration workflow. The lab is an independent teaching sample
with separate table names (`device_nodes`, `alert_events`) and a separate
default SQLite file. Do not treat the lab's `create_all` startup behavior as a
replacement for migrations in the main application.