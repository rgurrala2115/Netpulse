from sqlalchemy import create_engine, inspect
from sqlalchemy import select

from saga.models import AlertRule, Base, OutboxEvent, ProbeSlot, ProvisionedTarget, SagaDeadLetter, SagaExecution, SagaStepLog
from saga.orchestrator import TargetOnboardingSaga
from saga.steps import AssignProbeSlot, EnableAlertRule, RegisterNode, SagaStepError


def test_saga_schema_creates_on_sqlite():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    assert {"saga_executions", "saga_step_logs", "saga_outbox", "saga_dead_letters"} <= set(
        inspect(engine).get_table_names()
    )
    engine.dispose()


class FailingAlertRule(EnableAlertRule):
    def forward(self, session, execution):
        raise SagaStepError("simulated alert failure")


class FailingRelease(AssignProbeSlot):
    def __init__(self, failures):
        self.failures = failures
        self.attempts = 0

    def compensate(self, session, execution):
        self.attempts += 1
        if self.attempts <= self.failures:
            raise SagaStepError("simulated lock")
        return super().compensate(session, execution)


def make_saga(sessions, slot=None):
    return TargetOnboardingSaga(
        sessions, steps=[RegisterNode(), slot or AssignProbeSlot(), FailingAlertRule()],
        sleep=lambda delay: None,
    )


def test_happy_path(sessions):
    saga_id = TargetOnboardingSaga(sessions).start(
        {"target_id": "r1", "ip_address": "10.0.0.1"}, "corr"
    )
    with sessions() as session:
        assert session.get(SagaExecution, saga_id).status == "COMPLETED"
        assert session.get(ProvisionedTarget, "r1").status == "ACTIVE"
        assert session.get(ProbeSlot, "r1").active
        assert session.get(AlertRule, "r1").enabled


def test_rollback_compensates_completed_steps_in_reverse(sessions):
    saga_id = make_saga(sessions).start({"target_id": "r1", "ip_address": "10.0.0.1"}, "corr")
    with sessions() as session:
        assert session.get(SagaExecution, saga_id).status == "ROLLED_BACK"
        assert session.get(ProvisionedTarget, "r1").status == "DEPROVISIONED"
        assert not session.get(ProbeSlot, "r1").active
        logs = session.scalars(select(SagaStepLog).where(SagaStepLog.direction == "COMPENSATE", SagaStepLog.status == "SUCCEEDED").order_by(SagaStepLog.id)).all()
        assert [log.step_name for log in logs] == ["assign_probe_slot", "register_node"]


def test_transient_compensation_failure_is_retried(sessions):
    slot = FailingRelease(2)
    saga_id = make_saga(sessions, slot).start({"target_id": "r1", "ip_address": "10.0.0.1"}, "corr")
    with sessions() as session:
        assert slot.attempts == 3
        assert session.get(SagaExecution, saga_id).status == "ROLLED_BACK"
        failed_logs = session.scalars(select(SagaStepLog).where(
            SagaStepLog.direction == "COMPENSATE", SagaStepLog.status == "FAILED"
        )).all()
        assert len(failed_logs) == 2


def test_persistent_failure_dead_letters_and_resumes(sessions):
    slot = FailingRelease(3)
    saga = make_saga(sessions, slot)
    saga_id = saga.start({"target_id": "r1", "ip_address": "10.0.0.1"}, "corr")
    with sessions() as session:
        assert session.get(SagaExecution, saga_id).status == "COMPENSATION_FAILED"
        letter = session.get(SagaDeadLetter, saga_id)
        assert letter.failed_step_index == 1
        assert "simulated lock" in letter.traceback
        assert session.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "SagaInterventionRequired"))
    assert saga.resume_failed_compensation(saga_id) == "ROLLED_BACK"
    with sessions() as session:
        assert session.get(SagaDeadLetter, saga_id) is None
        assert not session.get(ProbeSlot, "r1").active
        assert session.get(ProvisionedTarget, "r1").status == "DEPROVISIONED"