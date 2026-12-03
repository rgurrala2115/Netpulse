import pytest
from sqlalchemy import func, select

from saga.models import OutboxEvent, ProbeSlot, ProvisionedTarget, SagaExecution, SagaIdempotency, SagaStepLog
from saga.steps import AssignProbeSlot, RegisterNode, SagaStepError, StepExecutor


def create_execution(sessions):
    with sessions.begin() as session:
        session.add(SagaExecution(
            saga_id="saga-1", correlation_id="corr", workflow_type="target_onboarding",
            status="RUNNING", current_step=0,
            payload_json={"target_id": "r1", "ip_address": "10.0.0.1"},
        ))


def test_duplicate_step_does_not_duplicate_slot_or_event(sessions):
    create_execution(sessions)
    executor = StepExecutor(sessions)
    executor.execute("saga-1", RegisterNode(), "FORWARD")
    first = executor.execute("saga-1", AssignProbeSlot(), "FORWARD")
    assert executor.execute("saga-1", AssignProbeSlot(), "FORWARD") == first
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(ProbeSlot)) == 1
        assert session.scalar(select(func.count()).select_from(OutboxEvent).where(OutboxEvent.event_type == "ProbeSlotAssigned")) == 1


def test_compensation_of_unexecuted_step_is_idempotent_noop(sessions):
    create_execution(sessions)
    executor = StepExecutor(sessions)
    result = executor.execute("saga-1", AssignProbeSlot(), "COMPENSATE")
    assert result == {"noop": True}
    assert executor.execute("saga-1", AssignProbeSlot(), "COMPENSATE") == result
    with pytest.raises(SagaStepError, match="already been compensated"):
        executor.execute("saga-1", AssignProbeSlot(), "FORWARD")
    with sessions() as session:
        assert session.scalar(select(SagaStepLog).where(SagaStepLog.direction == "COMPENSATE")).status == "NO_OP_COMPENSATED"
        assert session.scalar(select(func.count()).select_from(OutboxEvent)) == 1


def test_failed_step_rolls_back_mutation_guard_and_outbox(sessions):
    class FailedRegister(RegisterNode):
        def forward(self, session, execution):
            super().forward(session, execution)
            session.flush()
            raise SagaStepError("failure after write")

    create_execution(sessions)
    with pytest.raises(SagaStepError, match="failure after write"):
        StepExecutor(sessions).execute("saga-1", FailedRegister(), "FORWARD")
    with sessions() as session:
        assert session.get(ProvisionedTarget, "r1") is None
        assert session.scalar(select(func.count()).select_from(SagaIdempotency)) == 0
        assert session.scalar(select(func.count()).select_from(OutboxEvent)) == 0