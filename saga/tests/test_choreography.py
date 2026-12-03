from sqlalchemy import func, select

from saga.choreography import (
    EscalationFailed, IncidentService, InProcessEventBus, NotificationService,
    OutboxRelay, ProbeMarkedOffline, enqueue_event,
)
from saga.models import Incident, OutboxEvent, ProcessedEvent


class Gateway:
    def __init__(self, fail=False):
        self.fail = fail
        self.keys = []

    def send(self, event, *, idempotency_key):
        self.keys.append(idempotency_key)
        if self.fail:
            raise RuntimeError("delivery unavailable")


def run_flow(sessions, fail=False):
    bus = InProcessEventBus()
    gateway = Gateway(fail)
    IncidentService(sessions, bus)
    NotificationService(sessions, bus, gateway, sleep=lambda delay: None)
    root = ProbeMarkedOffline(target_id="r1", correlation_id="correlation-1")
    enqueue_event(sessions, root)
    assert OutboxRelay(sessions, bus).drain() == 3
    return bus, gateway, root


def test_escalation_success_propagates_trace(sessions):
    _, gateway, root = run_flow(sessions)
    with sessions() as session:
        events = session.scalars(select(OutboxEvent)).all()
        by_type = {event.event_type: event for event in events}
        assert {event.correlation_id for event in events} == {root.correlation_id}
        assert by_type["IncidentOpened"].payload_json["causation_id"] == root.event_id
        assert by_type["EscalationNotified"].payload_json["causation_id"] == by_type["IncidentOpened"].event_id
        assert gateway.keys == [by_type["IncidentOpened"].event_id]
        assert session.scalar(select(Incident)).status == "OPEN"


def test_failure_compensates_and_duplicate_is_ignored(sessions):
    bus, gateway, root = run_flow(sessions, fail=True)
    with sessions() as session:
        failure = session.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "EscalationFailed"))
        opened = session.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "IncidentOpened"))
        assert failure.correlation_id == root.correlation_id
        assert failure.payload_json["causation_id"] == opened.event_id
        event = EscalationFailed.model_validate(failure.payload_json)
        assert session.scalar(select(Incident)).status == "ESCALATION_UNDELIVERED"
        assert len(gateway.keys) == 3
        assert len(set(gateway.keys)) == 1
    bus.publish(event)
    bus.publish(event)
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(ProcessedEvent).where(
            ProcessedEvent.consumer == "incident_escalation_failed", ProcessedEvent.event_id == event.event_id,
        )) == 1
        assert session.scalar(select(func.count()).select_from(OutboxEvent)) == 3