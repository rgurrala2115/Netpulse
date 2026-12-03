"""Transactional onboarding steps and semantic compensations."""

from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from saga.models import (
    AlertRule,
    OutboxEvent,
    ProbeSlot,
    ProvisionedTarget,
    SagaExecution,
    SagaIdempotency,
    SagaStepLog,
)


class SagaStepError(Exception):
    """A saga step could not be completed."""


class SagaStep:
    name = ""
    event_type = ""

    def forward(self, session: Session, execution: SagaExecution) -> dict:
        raise NotImplementedError

    def compensate(self, session: Session, execution: SagaExecution) -> dict:
        raise NotImplementedError


class RegisterNode(SagaStep):
    name = "register_node"
    event_type = "NodeRegistered"

    def forward(self, session: Session, execution: SagaExecution) -> dict:
        payload = execution.payload_json
        if session.get(ProvisionedTarget, payload["target_id"]) is not None:
            raise SagaStepError("Target already exists")
        session.add(ProvisionedTarget(
            target_id=payload["target_id"], saga_id=execution.saga_id,
            ip_address=payload["ip_address"], status="PROVISIONING",
        ))
        return {"target_id": payload["target_id"]}

    def compensate(self, session: Session, execution: SagaExecution) -> dict:
        target = session.get(ProvisionedTarget, execution.payload_json["target_id"])
        if target is None or target.saga_id != execution.saga_id:
            return {"noop": True}
        target.status = "DEPROVISIONED"
        return {"target_id": target.target_id}


class AssignProbeSlot(SagaStep):
    name = "assign_probe_slot"
    event_type = "ProbeSlotAssigned"

    def forward(self, session: Session, execution: SagaExecution) -> dict:
        target_id = execution.payload_json["target_id"]
        target = session.get(ProvisionedTarget, target_id)
        if target is None or target.saga_id != execution.saga_id:
            raise SagaStepError("Saga target not found")
        slot = session.get(ProbeSlot, target_id)
        if slot is None:
            session.add(ProbeSlot(target_id=target_id, ip_address=target.ip_address, active=True))
        else:
            slot.active = True
        return {"target_id": target_id}

    def compensate(self, session: Session, execution: SagaExecution) -> dict:
        target_id = execution.payload_json["target_id"]
        target = session.get(ProvisionedTarget, target_id)
        slot = session.get(ProbeSlot, target_id)
        if target is None or target.saga_id != execution.saga_id or slot is None or not slot.active:
            return {"noop": True}
        slot.active = False
        return {"target_id": target_id}


class EnableAlertRule(SagaStep):
    name = "enable_alert_rule"
    event_type = "AlertRuleEnabled"

    def forward(self, session: Session, execution: SagaExecution) -> dict:
        target_id = execution.payload_json["target_id"]
        target = session.get(ProvisionedTarget, target_id)
        if target is None or target.saga_id != execution.saga_id:
            raise SagaStepError("Saga target not found")
        rule = session.get(AlertRule, target_id)
        if rule is None:
            session.add(AlertRule(target_id=target_id, enabled=True))
        else:
            rule.enabled = True
        target.status = "ACTIVE"
        return {"target_id": target_id}

    def compensate(self, session: Session, execution: SagaExecution) -> dict:
        target_id = execution.payload_json["target_id"]
        target = session.get(ProvisionedTarget, target_id)
        rule = session.get(AlertRule, target_id)
        if target is None or target.saga_id != execution.saga_id or rule is None or not rule.enabled:
            return {"noop": True}
        rule.enabled = False
        return {"target_id": target_id}


class StepExecutor:
    def __init__(self, sessions: sessionmaker):
        self.sessions = sessions

    def execute(self, saga_id: str, step: SagaStep, direction: str, next_step: int | None = None) -> dict:
        if direction not in {"FORWARD", "COMPENSATE"}:
            raise ValueError("Invalid step direction")
        key = f"{saga_id}:{step.name}:{direction}"
        try:
            with self.sessions.begin() as session:
                execution = session.get(SagaExecution, saga_id, with_for_update=True)
                if execution is None:
                    raise ValueError("Saga not found")
                previous = session.get(SagaIdempotency, key)
                if previous is not None:
                    return previous.result_json
                if direction == "FORWARD" and session.get(
                    SagaIdempotency, f"{saga_id}:{step.name}:COMPENSATE"
                ) is not None:
                    raise SagaStepError("Step has already been compensated")
                guard = SagaIdempotency(idempotency_key=key, status="STARTED", result_json={})
                session.add(guard)
                session.flush()
                action = step.forward if direction == "FORWARD" else step.compensate
                result = action(session, execution)
                guard.status = "SUCCEEDED"
                guard.result_json = result
                status = "NO_OP_COMPENSATED" if result.get("noop") else "SUCCEEDED"
                session.add(SagaStepLog(saga_id=saga_id, step_name=step.name, direction=direction, status=status))
                event_type = step.event_type if direction == "FORWARD" else "StepCompensated"
                session.add(OutboxEvent(
                    event_id=str(uuid4()), event_type=event_type,
                    correlation_id=execution.correlation_id,
                    payload_json={"saga_id": saga_id, "step_name": step.name, "direction": direction, "result": result},
                ))
                if next_step is not None:
                    execution.current_step = next_step
                return result
        except IntegrityError:
            with self.sessions() as session:
                previous = session.get(SagaIdempotency, key)
                if previous is not None and previous.status == "SUCCEEDED":
                    return previous.result_json
            raise