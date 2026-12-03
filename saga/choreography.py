"""Event-driven offline escalation with transactional consumers and outbox."""

import random
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Protocol
from uuid import uuid4

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from saga.models import Incident, OutboxEvent, ProcessedEvent


class EventEnvelope(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    correlation_id: str
    causation_id: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProbeMarkedOffline(EventEnvelope):
    target_id: str


class IncidentOpened(EventEnvelope):
    target_id: str
    incident_id: str


class EscalationNotified(EventEnvelope):
    incident_id: str


class EscalationFailed(EventEnvelope):
    incident_id: str
    reason: str


EVENT_TYPES = {event.__name__: event for event in (
    ProbeMarkedOffline, IncidentOpened, EscalationNotified, EscalationFailed
)}


class NotificationGateway(Protocol):
    def send(self, event: IncidentOpened, *, idempotency_key: str) -> None: ...


class EventBus(Protocol):
    def subscribe(self, event_type: type[EventEnvelope], handler: Callable) -> None: ...

    def publish(self, event: EventEnvelope) -> None: ...


class InProcessEventBus:
    def __init__(self):
        self._handlers: dict[type, list[Callable]] = defaultdict(list)

    def subscribe(self, event_type: type[EventEnvelope], handler: Callable) -> None:
        self._handlers[event_type].append(handler)

    def publish(self, event: EventEnvelope) -> None:
        for handler in self._handlers[type(event)]:
            handler(event)


def add_event(session: Session, event: EventEnvelope) -> None:
    session.add(OutboxEvent(
        event_id=event.event_id, event_type=type(event).__name__,
        correlation_id=event.correlation_id, payload_json=event.model_dump(mode="json"),
    ))


def enqueue_event(sessions: sessionmaker, event: EventEnvelope) -> None:
    with sessions.begin() as session:
        add_event(session, event)


def consume_once(sessions: sessionmaker, consumer: str, event: EventEnvelope, action: Callable) -> None:
    try:
        with sessions.begin() as session:
            existing = session.scalar(select(ProcessedEvent).where(
                ProcessedEvent.consumer == consumer, ProcessedEvent.event_id == event.event_id,
            ))
            if existing is not None:
                return
            session.add(ProcessedEvent(consumer=consumer, event_id=event.event_id))
            session.flush()
            action(session, event)
    except IntegrityError:
        with sessions() as session:
            existing = session.scalar(select(ProcessedEvent).where(
                ProcessedEvent.consumer == consumer, ProcessedEvent.event_id == event.event_id,
            ))
            if existing is None:
                raise


class IncidentService:
    def __init__(self, sessions: sessionmaker, bus: EventBus):
        self.sessions = sessions
        bus.subscribe(ProbeMarkedOffline, self.on_offline)
        bus.subscribe(EscalationFailed, self.on_escalation_failed)

    def on_offline(self, event: ProbeMarkedOffline) -> None:
        def action(session, parent):
            incident = Incident(incident_id=str(uuid4()), target_id=parent.target_id, status="OPEN")
            session.add(incident)
            add_event(session, IncidentOpened(
                correlation_id=parent.correlation_id, causation_id=parent.event_id,
                incident_id=incident.incident_id, target_id=parent.target_id,
            ))
        consume_once(self.sessions, "incident_offline", event, action)

    def on_escalation_failed(self, event: EscalationFailed) -> None:
        def action(session, parent):
            incident = session.get(Incident, parent.incident_id)
            if incident is None:
                raise ValueError("Incident not found")
            incident.status = "ESCALATION_UNDELIVERED"
        consume_once(self.sessions, "incident_escalation_failed", event, action)


class NotificationService:
    def __init__(
        self, sessions: sessionmaker, bus: EventBus, gateway: NotificationGateway,
        sleep: Callable[[float], None] = time.sleep, base_delay: float = 0.1,
    ):
        self.sessions = sessions
        self.gateway = gateway
        self.sleep = sleep
        self.base_delay = base_delay
        bus.subscribe(IncidentOpened, self.on_incident_opened)

    def on_incident_opened(self, event: IncidentOpened) -> None:
        def action(session, parent):
            for attempt in range(1, 4):
                try:
                    self.gateway.send(parent, idempotency_key=parent.event_id)
                except Exception as error:
                    if attempt < 3:
                        self.sleep(self.base_delay * (2 ** (attempt - 1)) * random.uniform(0.5, 1.5))
                    else:
                        add_event(session, EscalationFailed(
                            incident_id=parent.incident_id, correlation_id=parent.correlation_id,
                            causation_id=parent.event_id, reason=str(error),
                        ))
                else:
                    add_event(session, EscalationNotified(
                        incident_id=parent.incident_id, correlation_id=parent.correlation_id,
                        causation_id=parent.event_id,
                    ))
                    return
        consume_once(self.sessions, "notification_incident_opened", event, action)


class OutboxRelay:
    def __init__(self, sessions: sessionmaker, bus: EventBus):
        self.sessions = sessions
        self.bus = bus

    def drain(self, limit: int = 100) -> int:
        delivered = 0
        while delivered < limit:
            with self.sessions() as session:
                record = session.scalars(select(OutboxEvent).where(
                    OutboxEvent.published_at.is_(None), OutboxEvent.event_type.in_(EVENT_TYPES),
                ).order_by(OutboxEvent.created_at, OutboxEvent.event_id).limit(1)).first()
                if record is None:
                    break
                event_id = record.event_id
                event = EVENT_TYPES[record.event_type].model_validate(record.payload_json)
            self.bus.publish(event)
            with self.sessions.begin() as session:
                record = session.get(OutboxEvent, event_id)
                record.published_at = datetime.now(timezone.utc)
            delivered += 1
        return delivered