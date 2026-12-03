# NetPulse Saga Lab

This standalone lab illustrates orchestrated target onboarding, transactional
outbox writes, idempotent retries, compensation recovery, and event-driven
offline escalation. All lab implementation, migration, and test files live in
this directory. The existing NetPulse API and `DeviceRepository` are unchanged.

The repository does not have a pre-existing outbox, probe-slot allocator,
incident service, or notification gateway. This lab therefore supplies its own
tables and in-process interfaces. `saga_targets`, `saga_probe_slots`, and
`saga_alert_rules` model local provisioning state; they do not register devices
in the main application's `devices` table or configure real pollers and rules.
Similarly, the choreography starts only when a caller enqueues a
`ProbeMarkedOffline` event; it is not connected automatically to existing
offline alerts.

## Onboarding flowchart

Each forward or compensation step commits separately. If a forward step fails,
only completed steps are compensated in reverse order.

```mermaid
flowchart TD
    Start["CLI or Python caller starts onboarding"] --> Register["Register target: PROVISIONING"]
    Register --> Slot["Assign probe slot"]
    Slot --> Rule["Enable alert rule and activate target"]
    Rule --> Done["Saga COMPLETED"]
    Register -->|"failure"| Rollback["Compensate completed steps in reverse order"]
    Slot -->|"failure"| Rollback
    Rule -->|"failure"| Rollback
    Register -.-> StepCommit["Each successful step commits its mutation, key, log and outbox event"]
    Slot -.-> StepCommit
    Rule -.-> StepCommit
    Rollback --> Retry{"Compensation succeeds within 3 attempts?"}
    Retry -->|"Yes"| RolledBack["Saga ROLLED_BACK"]
    Retry -->|"No"| DeadLetter["COMPENSATION_FAILED: dead letter and intervention outbox event"]
    DeadLetter --> Resume["Operator resumes failed compensation"]
    Resume --> Rollback
```

## Saga state graph

```mermaid
stateDiagram-v2
  [*] --> PENDING
  PENDING --> RUNNING
  RUNNING --> COMPLETED: all steps succeed
  RUNNING --> COMPENSATING: forward step fails
  COMPENSATING --> ROLLED_BACK: all compensations succeed
  COMPENSATING --> COMPENSATION_FAILED: retries exhausted
  COMPENSATION_FAILED --> COMPENSATING: operator resumes
  COMPLETED --> [*]
  ROLLED_BACK --> [*]
```

## Escalation event graph

```mermaid
flowchart LR
    Caller["Python caller"] --> Offline["ProbeMarkedOffline"]
    Offline --> Outbox1["Outbox and relay"]
    Outbox1 --> Incident["IncidentService creates incident"]
    Incident --> Opened["IncidentOpened via outbox and relay"]
    Opened --> Notify["NotificationService: up to 3 attempts"]
    Notify -->|"delivered"| Notified["EscalationNotified in outbox"]
    Notify -->|"retries exhausted"| Failed["EscalationFailed via outbox and relay"]
    Failed --> Compensation["IncidentService: ESCALATION_UNDELIVERED"]
```

Events are delivered by the lab's explicitly invoked in-process relay, not by
an automatically running production message broker.

## Contents

- `models.py`: execution state, step logs, idempotency records, outbox, dead
  letters, and local provisioning and incident models.
- `steps.py`: forward and compensating handlers and transactional step executor.
- `orchestrator.py`: sequential execution, reverse compensation, retry, and
  operator recovery.
- `choreography.py`: typed events, injectable bus and notification gateway,
  deduplicated consumers, and an in-process outbox relay.
- `cli.py`: start, inspect, and resume onboarding sagas.
- `alembic.ini` and `migrations/`: independent saga schema migration using
  its own `saga_alembic_version` table.
- `tests/`: isolated SQLite integration and fault-injection tests.

## Install and set up

From the repository root, using Python 3.12 or newer:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

For a local SQLite lab database, configure and apply the saga migration:

```sh
export SAGA_DATABASE_URL="sqlite:///./saga_lab.db"
python -m alembic -c saga/alembic.ini upgrade head
```

Alternatively set `SAGA_DATABASE_URL` to a synchronous SQLAlchemy MySQL URL,
such as `mysql+pymysql://USER:PASSWORD@127.0.0.1:3306/DATABASE`. Provision
the database and user separately, and avoid committing credentials. If
`SAGA_DATABASE_URL` is unset, the lab uses the main app's `DATABASE_URL` (or
its configured MySQL default). It does not read the async URL from the
separate `Fastapi/` lab.

The saga migration is independent of the main application's Alembic revision
history. Applying the main migration alone does not create saga tables.
Downgrading the saga migration deletes all saga tables and their data:

```sh
python -m alembic -c saga/alembic.ini downgrade base
```

## Onboarding and recovery

Start a saga and inspect it using the returned `saga_id`:

```sh
python -m saga.cli start router-01 10.0.0.1 request-001
python -m saga.cli status SAGA_ID
```

The orchestrator records the payload and correlation ID, then runs
`register_node`, `assign_probe_slot`, and `enable_alert_rule` in order. Each
step has a separate local database transaction. Successful completion marks the
target `ACTIVE` and the saga `COMPLETED`. The status command also reports the
current step index and any forward failure reason.

Each step uses `{saga_id}:{step_name}:{direction}` as its idempotency key.
The key, business mutation, step log, outbox event, and progress update commit
together. A repeated successful step returns the cached result. A compensation
of a missing resource records `NO_OP_COMPENSATED`; a later forward delivery
for that compensated step is rejected. Compensations modify status or enabled
flags rather than deleting audit records.

If a forward step fails, the completed steps are compensated in reverse order.
Each compensation is attempted up to three times with exponential backoff and
jitter. A persistent failure leaves the saga `COMPENSATION_FAILED`, records
the failed index, payload and traceback in `saga_dead_letters`, and writes a
high-priority `SagaInterventionRequired` outbox row. Once the underlying
problem is fixed, resume from that step:

```sh
python -m saga.cli resume SAGA_ID
```

Successful recovery finishes as `ROLLED_BACK` and removes the active dead
letter. Prior step logs and outbox records remain. Inspect and restrict access
to dead-letter payloads and tracebacks because they may contain sensitive data.

## Choreography

The escalation chain is `ProbeMarkedOffline` -> `IncidentOpened` ->
`EscalationNotified`. Each child event copies the correlation ID and uses its
parent's event ID as its causation ID. A notification gateway is injected via
the `NotificationGateway` interface. After three failed delivery attempts,
the notification service emits `EscalationFailed`; the incident service
marks the incident `ESCALATION_UNDELIVERED`. Each consumer stores its processed
event ID in the same transaction as its database changes and outgoing event.

Example wiring from Python, after applying the saga migration:

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from saga.choreography import (
    IncidentService, InProcessEventBus, NotificationService,
    OutboxRelay, ProbeMarkedOffline, enqueue_event,
)


class ExampleGateway:
    def send(self, event, *, idempotency_key):
        print("Would notify for", event.incident_id, "with key", idempotency_key)


engine = create_engine("sqlite:///./saga_lab.db")
sessions = sessionmaker(bind=engine, expire_on_commit=False)
bus = InProcessEventBus()
IncidentService(sessions, bus)
NotificationService(sessions, bus, ExampleGateway())
enqueue_event(sessions, ProbeMarkedOffline(target_id="router-01", correlation_id="request-002"))
OutboxRelay(sessions, bus).drain()
engine.dispose()
```

The example gateway prints a message; it does not send email or a webhook.
The relay drains known choreography events only. Onboarding step events and
`SagaInterventionRequired` remain in the outbox for an operator or a separately
implemented publisher; no background worker or broker is started automatically.
The relay provides at-least-once delivery: a crash between publishing and
marking a row published may cause redelivery. Consumers must deduplicate.
External notification delivery cannot be atomic with a database transaction;
a real gateway must honor the supplied event ID as an idempotency key.

This synchronous in-process example is designed for one active orchestrator
per saga and a single relay worker. It does not implement leases, distributed
worker coordination, broker integration, or atomic integration with the main
app's offline event transaction. Notification retries also hold a local
consumer transaction open while calling the gateway. Those concerns need a
separate production design before using real remote dependencies.

## Tests

```sh
python -m pytest -q saga/tests
```

Tests use temporary SQLite databases and cover completion, reverse-order
rollback, retry and dead-letter recovery, idempotency and transactional
rollback, event tracing and duplicate consumption, plus migration and CLI
operation. MySQL should also be tested against a dedicated database before
deployment; the SQLite suite does not establish MySQL concurrency behavior.

## Next improvements

1. Integrate with the existing device repository and offline-alert transaction,
  defining how real provisioning states map to the main API's device statuses.
2. Add a durable outbox publisher, a broker adapter, and idempotent real
  notification/provisioning gateways; publish intervention events to operators.
3. Add worker leases and concurrency controls, and move network retries outside
  long-lived database transactions.
4. Run MySQL integration, concurrency, crash-recovery, and migration tests in CI;
  add metrics and alerts for pending outbox messages and dead letters.