# FastAPI, MySQL and SQLAlchemy 2.0 Lab

This standalone lab demonstrates async SQLAlchemy 2.0 with FastAPI, Pydantic
schemas, atomic writes, eager-loaded relationships and integration tests. It
defaults to SQLite for a no-service local run. The main NetPulse app remains
under `app/` and is not changed by this lab.

## Request flowchart

```mermaid
flowchart TD
    Client["HTTP client"] --> API["FastAPI route and Pydantic validation"]
    API -->|"invalid input"| Invalid["422 validation error"]
    API --> Session["Request-scoped AsyncSession"]
    Session --> Request{"Endpoint"}
    Request -->|"POST /devices"| Create["Create device and INFO alert in one transaction"]
    Create -->|"commit"| Created["Reload created device with alerts"]
    Create -->|"integrity error"| Conflict["409 Conflict"]
    Created --> DeviceResponse["Return one device with alerts"]
    Request -->|"GET /devices"| List["Select devices and eagerly load alerts"]
    List --> ListResponse["Return a list of devices"]
    Request -->|"PATCH status"| Find["Select device and eagerly load alerts"]
    Find -->|"not found"| Missing["404 Not Found"]
    Find -->|"found"| Update["Update status and add WARNING alert in one transaction"]
    Update -->|"commit"| DeviceResponse
```

## Data graph

```mermaid
erDiagram
  DEVICE_NODES ||--o{ ALERT_EVENTS : has
  DEVICE_NODES {
    int id PK
    string hostname UK
    string ip_address
    string status
    datetime created_at
  }
  ALERT_EVENTS {
    int id PK
    int device_id FK
    string severity
    string message
  }
```

The relationship is eagerly loaded for responses. The startup lifespan creates
these lab tables, which are separate from the main application's tables.

## Install

From the repository root, create a virtual environment and install the lab
dependencies:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r Fastapi/requirements.txt
```

For Windows PowerShell, create and activate the environment with:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r Fastapi/requirements.txt
```

`cryptography` is included for MySQL 8 authentication methods such as
`caching_sha2_password`.

## Run with SQLite

The default database is `./netpulse_lab.db`. Start from the repository root:

```sh
uvicorn fastapi_sqlalchemy_lab:app --app-dir Fastapi --reload
```

Tables are created at application startup. Browse `http://127.0.0.1:8000/docs`
for the interactive API documentation.

## Run with MySQL

Start a local MySQL 8 container for the lab:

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

Or provision an existing local MySQL server:

```sh
mysql -u root -p -e "
  CREATE DATABASE IF NOT EXISTS netpulse_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  CREATE USER IF NOT EXISTS 'netpulse_user'@'localhost' IDENTIFIED BY 'netpulse_pass';
  GRANT ALL PRIVILEGES ON netpulse_db.* TO 'netpulse_user'@'localhost';
  FLUSH PRIVILEGES;
"
```

Set the async connection URL and launch the app:

```sh
export DATABASE_URL="mysql+aiomysql://netpulse_user:netpulse_pass@127.0.0.1:3306/netpulse_db?charset=utf8mb4"
uvicorn fastapi_sqlalchemy_lab:app --app-dir Fastapi --host 0.0.0.0 --port 8000 --reload
```

PowerShell equivalent:

```powershell
$env:DATABASE_URL="mysql+aiomysql://netpulse_user:netpulse_pass@127.0.0.1:3306/netpulse_db?charset=utf8mb4"
uvicorn fastapi_sqlalchemy_lab:app --app-dir Fastapi --host 0.0.0.0 --port 8000 --reload
```

## API walkthrough

Create a device and its initial alert in one transaction:

```sh
curl -X POST http://127.0.0.1:8000/devices \
  -H "Content-Type: application/json" \
  -d '{"hostname":"edge-sw-01","ip_address":"192.168.10.1"}'
```

Repeating the request with the same hostname returns `409 Conflict`. Change
the device status and append an audit alert:

```sh
curl -X PATCH "http://127.0.0.1:8000/devices/1/status?new_status=MAINTENANCE"
curl http://127.0.0.1:8000/devices
```

`GET /devices` uses `selectinload` to eagerly fetch alerts and avoid N+1
queries or implicit async lazy loads. The create and status endpoints keep
their related writes inside one transaction; the create endpoint translates a
duplicate hostname integrity error to HTTP 409.

## Test

Run the integration suite from the repository root. Tests use an isolated
temporary SQLite database by default:

```sh
python -m pytest -q Fastapi/test_fastapi_sqlalchemy.py
```

To run against a dedicated MySQL test database, create it and grant access to
the lab user, then set `TEST_DATABASE_URL`:

```sh
mysql -u root -prootpass -e "CREATE DATABASE IF NOT EXISTS netpulse_test_db CHARACTER SET utf8mb4; GRANT ALL PRIVILEGES ON netpulse_test_db.* TO 'netpulse_user'@'localhost';"
export TEST_DATABASE_URL="mysql+aiomysql://netpulse_user:netpulse_pass@127.0.0.1:3306/netpulse_test_db?charset=utf8mb4"
python -m pytest -q Fastapi/test_fastapi_sqlalchemy.py
```

Use a dedicated test database: the suite drops and recreates its mapped tables.

## SQLAlchemy 2.0 quick reference

Prefer typed `Mapped[]` models and explicit `select()`, `update()` and
`delete()` statements over legacy `session.query()` calls. For async sessions,
eager-load relationships before response serialization and keep related writes
inside `async with session.begin()`.

| Mode | Driver | SQLAlchemy URL |
| --- | --- | --- |
| Async (used by this lab) | `aiomysql` | `mysql+aiomysql://user:pass@localhost:3306/netpulse_db?charset=utf8mb4` |
| Async alternative | `asyncmy` | `mysql+asyncmy://user:pass@localhost:3306/netpulse_db?charset=utf8mb4` |
| Sync | `PyMySQL` | `mysql+pymysql://user:pass@localhost:3306/netpulse_db?charset=utf8mb4` |

The alternative drivers are not installed by the lab requirements. Install
`asyncmy` or `PyMySQL` separately if you want to use those URLs.

```python
from sqlalchemy import delete, select, update

# Atomic create: flush makes the generated ID available before commit.
async with session.begin():
    node = DeviceNode(hostname="core-rtr-01", ip_address="10.10.1.1")
    session.add(node)
    await session.flush()
    session.add(
        AlertEvent(device_id=node.id, severity="INFO", message="Onboarded")
    )

# Read by primary key or with an explicit select statement.
node = await session.get(DeviceNode, node_id)
node = (
    await session.execute(
        select(DeviceNode).where(DeviceNode.hostname == "core-rtr-01")
    )
).scalar_one_or_none()

# Eager-load related alerts to avoid implicit async lazy loads.
nodes = (
    await session.execute(
        select(DeviceNode)
        .options(selectinload(DeviceNode.alerts))
        .where(DeviceNode.status == "ACTIVE")
        .order_by(DeviceNode.id.desc())
        .offset(0)
        .limit(50)
    )
).scalars().all()

# Atomic bulk update and delete.
await session.execute(
    update(DeviceNode)
    .where(DeviceNode.id == node_id)
    .values(status="MAINTENANCE")
)
await session.execute(delete(DeviceNode).where(DeviceNode.id == node_id))
await session.commit()
```

For MySQL connection pools, this lab enables `pool_pre_ping=True` and
`pool_recycle=1800` to reduce stale-connection failures. `expire_on_commit=False`
allows already-loaded ORM attributes to remain available after a transaction.

  ## Troubleshooting and experiments

  | Symptom | Cause | Resolution |
  | --- | --- | --- |
  | `MissingGreenlet` during serialization | A relationship was accessed lazily or an expired attribute triggered IO. | Keep `expire_on_commit=False` and eager-load relationships with `selectinload`. |
  | MySQL server has gone away | An idle pooled connection expired. | Use `pool_pre_ping=True` and `pool_recycle=1800`. |
  | `cryptography` required for authentication | MySQL 8 may use `caching_sha2_password`. | Install the lab requirements in the active virtual environment. |
  | VARCHAR requires a length | MySQL needs sized string columns. | Declare explicit lengths, as the models in this lab do. |

  To explore the async behavior, try setting `expire_on_commit=True` in
  `AsyncSessionLocal` and observe attribute access after commit. Then remove
  `selectinload` from `list_devices` and observe why eager loading matters when
  the response schema serializes nested alerts.

  ## Next improvements

  1. Validate IP addresses and constrain status values and lengths consistently
    across SQLite and MySQL.
  2. Add pagination and explicit tests for invalid input and transactional failures.
  3. Use migrations instead of startup `create_all` for deployed environments,
    and run the integration suite against a dedicated MySQL instance in CI.
  4. Restrict duplicate-hostname error handling to the relevant constraint and
    add authentication and authorization before exposing the API publicly.