# NetPulse

Create and activate a virtual environment, install dependencies, and start the app:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the eight endpoints, or
http://127.0.0.1:8000/openapi.json for the generated contract. FastAPI builds
OpenAPI from the routes, response codes, and Pydantic models. The Swagger UI
assets are served locally, so the interactive documentation works offline.

## Swagger walkthrough

Copy `.env.example` to `.env`, configure MySQL, then create the database and
apply migrations. Persistent records survive normal Uvicorn restarts. In
`POST /devices`, select **Try it out**, enter the following, and
execute (201):

```json
{
	"device_id": "RTR-101",
	"name": "Branch Router",
	"device_type": "router",
	"ip_address": "192.168.10.1",
	"status": "online"
}
```

In `PATCH /devices/{device_id}/status`, enter `RTR-101` and execute twice with
`{"status": "offline"}` (200 each time). `GET /alerts` contains exactly one
alert. Registering `RTR-101` again returns 409. If it already exists, use a
different ID such as `RTR-102`.

Register a second device with `device_id` `SW-102`, device type `switch`, and
IP address `192.168.10.2`. `GET /devices/summary` reports device counts and
sorted unique device types. `GET /devices/RTR-101/probe` simulates an async
check without contacting a device, changing its status, or creating an alert.

Compare sequential and concurrent simulated probes with:

```sh
python -m examples.async_probe_demo
```

Run the isolated tests from the project root with:

```sh
python -m pytest -q
```

## Architecture

- Routes validate HTTP requests and translate service errors to HTTP responses.
- The service enforces device rules and detects online-to-offline transitions.
- The repository owns the in-memory device and alert collections and returns copies;
	its protocol defines the contract used by the service and event handler.
- The event handler records a UTC-stamped offline alert through the repository.

NetPulse is one deployable modular monolith: its layers run together in one
application process. The MySQL repository implements the same protocol methods
and is injected into the service; changing repositories does not change business
rules.

### Project workflow and feature map

The repository contains three separate execution paths. The diagram shows
where each feature lives; arrows do not imply integration between the main
application and the standalone labs.

```mermaid
flowchart TD
	subgraph Main["Main NetPulse app: app.main"]
		Client["React console or API client"] --> Routes["FastAPI routes and request tracing"]
		Routes --> Service["DeviceService"]
		Service --> Repo["DeviceRepository contract"]
		Repo --> MySQL["MySQL repository and database"]
		Repo --> Mongo["MongoDB repository and database"]
		Service -->|"online to offline"| Alert["Offline alert handler"]
		Alert --> Repo
		Routes --> Probe["Simulated probe"]
	end

	subgraph AsyncLab["Standalone FastAPI lab: Fastapi/"]
		LabClient["API client or Swagger"] --> LabAPI["Async FastAPI routes"]
		LabAPI --> LabDB["Async SQLAlchemy: SQLite or MySQL"]
		LabDB --> LabRows["Device nodes and alert events"]
	end

	subgraph SagaLab["Standalone saga lab: saga/"]
		Operator["CLI or Python caller"] --> Orchestrator["Onboarding orchestrator"]
		Orchestrator --> Steps["Register target, assign slot, enable rule"]
		Steps --> SagaDB["Saga tables: state, idempotency and outbox"]
		Orchestrator -->|"failure"| Recovery["Reverse compensation, retries and dead letter"]
		Recovery --> SagaDB
		EventCaller["Python caller enqueues offline event"] --> Relay["In-process outbox relay"]
		Relay --> Escalation["Incident and notification handlers"]
		Escalation --> SagaDB
	end
```

The main app selects either MySQL or MongoDB; its in-memory repository is used
for isolated tests. The saga CLI and event relay are invoked separately: neither
the main app's device registration nor its offline alert automatically starts a
saga. The two labs have separate data models and migrations or setup steps.

### Main device-update workflow

```mermaid
flowchart TD
	Request["PATCH device status"] --> Find["Find device and remember previous status"]
	Find --> Exists{"Device found?"}
	Exists -- No --> Missing["Return 404"]
	Exists -- Yes --> Update["Update device status"]
	Update --> Transition{"Was it online and is it now offline?"}
	Transition -- Yes --> SaveAlert["Save one offline alert through repository"]
	Transition -- No --> Response["Return updated device"]
	SaveAlert --> Response
```

### Device status graph

```mermaid
stateDiagram-v2
		[*] --> online: register online
		[*] --> offline: register offline
		online --> offline: update; create one alert
		offline --> online: update
		online --> online: repeated update; no alert
		offline --> offline: repeated update; no alert
```

### Standalone labs

- [FastAPI and SQLAlchemy lab](Fastapi/README.md): async SQLAlchemy with a
	separate device schema and HTTP API.
- [Saga lab](saga/README.md): isolated onboarding and escalation examples,
	with its own migration, outbox, and operator commands.

Neither lab is automatically wired into the main application's routes or
repository. See each guide for setup, workflow diagrams, and limitations.

## MySQL, Alembic and runtime

The app stores devices and alerts in MySQL. Copy `.env.example` to `.env`, ensure
MySQL is running, and set `DATABASE_URL` or the individual `MYSQL_*` values.
Apply migrations from the project root:

```sh
alembic upgrade head
alembic current
```

The SQLAlchemy session is request-scoped: it commits once after successful
request completion, rolls back on exceptions, and closes in `finally`. Never commit
inside the service or repository. `.env`, virtual environments and database files
are excluded from Git.

The initial migration creates `devices` and `alerts`; the second migration adds
the optional `devices.location` column. Review migrations with:

```sh
alembic downgrade -1
alembic upgrade head
```

Uvicorn is the ASGI server and FastAPI is the ASGI application. ASGI supports
async endpoints such as the simulated probe. Database operations use synchronous
SQLAlchemy, so HTTP data routes use `def` to avoid blocking async code. WSGI is
the older synchronous Python web interface and does not use the ASGI protocol.

## Structured logs and request tracing

NetPulse emits JSON application events through `structlog`. Every response has an
`X-Request-ID`: a supplied safe ID is returned; otherwise the app generates a
UUID hex value. Route, service, alert and completion events share `request_id`,
while `device_id` identifies the device. INFO records normal activity, WARNING
records handled domain errors, and ERROR records unexpected failures.

Do not log request bodies, passwords, tokens or connection URLs. The redaction
processor masks exact `password`, `token`, `api_key`, `authorization` and `secret`
keys as a last-resort safety net.

## MongoDB backend

The same repository contract is also implemented by `MongoDeviceRepository`.
Install the requirements, ensure MongoDB is reachable, and set
`REPOSITORY_BACKEND=mongodb` in `.env`; configure `MONGODB_URI`,
`MONGODB_DB_NAME`, `DEVICES_COLLECTION`, and `ALERTS_COLLECTION` as needed.
MongoDB remains opt-in, so the existing MySQL backend stays the default. On
startup the app creates a unique index on `devices.device_id` and lookup indexes
on `alerts.device_id` and `alerts.timestamp`. The Mongo client is closed during
application shutdown.

Verify collections and indexes from the project root after copying `.env.example`
to `.env` and selecting the MongoDB backend:

```sh
python -c "from app.config import DEVICES_COLLECTION; from app.db.mongo import get_db; from app.db.collections import ensure_indexes; db = get_db(); ensure_indexes(db); print(db.list_collection_names(), db[DEVICES_COLLECTION].index_information())"
```

The optional `location` device field is included in new MongoDB documents and
defaults to `None` when reading documents created before that field existed.

## React frontend

The React + Vite console lives in `frontend/`. Copy `frontend/.env.example` to
`frontend/.env`, then set `VITE_API_BASE_URL` if the FastAPI server is not at
`http://localhost:8000`. Start the backend with `uvicorn app.main:app --reload`
and the frontend with:

```sh
cd frontend
npm install
npm run dev
```

The API client in `frontend/src/api/` centralizes requests. FastAPI allows the
Vite development origins `localhost:5173` and `127.0.0.1:5173` for credentialed
requests.

## Next improvements

1. Add authentication and authorization before deploying the API beyond a
	trusted environment, and configure allowed origins for deployment.
2. Run MySQL and MongoDB integration tests in CI, including migration and
	concurrent update scenarios.
3. Integrate the saga lab deliberately with the device repository and offline
	alert pipeline, including durable event delivery and operational monitoring.
4. Extend device monitoring beyond simulated probes with timeouts, retry limits,
	and clear failure reporting.