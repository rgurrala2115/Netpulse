"""Resumable onboarding orchestration and compensation recovery."""

import random
import time
import traceback
from collections.abc import Callable
from uuid import uuid4

import structlog
from sqlalchemy.orm import sessionmaker

from saga.models import OutboxEvent, SagaDeadLetter, SagaExecution, SagaStepLog
from saga.steps import AssignProbeSlot, EnableAlertRule, RegisterNode, SagaStep, StepExecutor

logger = structlog.get_logger("netpulse")


class TargetOnboardingSaga:
    def __init__(
        self,
        sessions: sessionmaker,
        steps: list[SagaStep] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        base_delay: float = 0.1,
    ):
        self.sessions = sessions
        self.steps = steps if steps is not None else [RegisterNode(), AssignProbeSlot(), EnableAlertRule()]
        self.executor = StepExecutor(sessions)
        self.sleep = sleep
        self.base_delay = base_delay

    def start(self, payload: dict, correlation_id: str, saga_id: str | None = None) -> str:
        if not payload.get("target_id") or not payload.get("ip_address") or not correlation_id:
            raise ValueError("target_id, ip_address and correlation_id are required")
        saga_id = saga_id or str(uuid4())
        with self.sessions.begin() as session:
            session.add(SagaExecution(
                saga_id=saga_id, correlation_id=correlation_id, workflow_type="target_onboarding",
                status="PENDING", current_step=0, payload_json=payload,
            ))
        self.run(saga_id)
        return saga_id

    def _state(self, saga_id: str) -> tuple[str, int, str]:
        with self.sessions() as session:
            execution = session.get(SagaExecution, saga_id)
            if execution is None:
                raise ValueError("Saga not found")
            return execution.status, execution.current_step, execution.correlation_id

    def run(self, saga_id: str) -> str:
        status, current_step, correlation_id = self._state(saga_id)
        log = logger.bind(saga_id=saga_id, correlation_id=correlation_id)
        if status in {"COMPLETED", "ROLLED_BACK", "COMPENSATION_FAILED"}:
            return status
        if status == "COMPENSATING":
            return self._compensate(saga_id, log)
        with self.sessions.begin() as session:
            execution = session.get(SagaExecution, saga_id, with_for_update=True)
            if execution.status == "PENDING":
                execution.status = "RUNNING"
        for index in range(current_step, len(self.steps)):
            try:
                self.executor.execute(saga_id, self.steps[index], "FORWARD", index + 1)
                log.info("saga_step_completed", step=self.steps[index].name)
            except Exception as error:
                with self.sessions.begin() as session:
                    execution = session.get(SagaExecution, saga_id, with_for_update=True)
                    execution.status = "COMPENSATING"
                    execution.error_reason = str(error)
                    session.add(SagaStepLog(
                        saga_id=saga_id, step_name=self.steps[index].name,
                        direction="FORWARD", status="FAILED",
                    ))
                log.warning("saga_step_failed", step=self.steps[index].name, error=str(error))
                return self._compensate(saga_id, log)
        with self.sessions.begin() as session:
            execution = session.get(SagaExecution, saga_id, with_for_update=True)
            execution.status = "COMPLETED"
        log.info("saga_completed")
        return "COMPLETED"

    def _compensate(self, saga_id: str, log) -> str:
        _, current_step, _ = self._state(saga_id)
        for index in range(current_step - 1, -1, -1):
            for attempt in range(1, 4):
                try:
                    self.executor.execute(saga_id, self.steps[index], "COMPENSATE", index)
                    log.info("saga_step_compensated", step=self.steps[index].name, attempt=attempt)
                    break
                except Exception:
                    failure_trace = traceback.format_exc()
                    with self.sessions.begin() as session:
                        session.add(SagaStepLog(
                            saga_id=saga_id, step_name=self.steps[index].name,
                            direction="COMPENSATE", status="FAILED",
                        ))
                    if attempt < 3:
                        self.sleep(self.base_delay * (2 ** (attempt - 1)) * random.uniform(0.5, 1.5))
                    else:
                        with self.sessions.begin() as session:
                            execution = session.get(SagaExecution, saga_id, with_for_update=True)
                            execution.status = "COMPENSATION_FAILED"
                            letter = session.get(SagaDeadLetter, saga_id)
                            if letter is None:
                                letter = SagaDeadLetter(saga_id=saga_id, failed_step_index=index, traceback=failure_trace, payload_json=execution.payload_json)
                                session.add(letter)
                            else:
                                letter.failed_step_index = index
                                letter.traceback = failure_trace
                                letter.payload_json = execution.payload_json
                            session.add(OutboxEvent(
                                event_id=str(uuid4()), event_type="SagaInterventionRequired",
                                correlation_id=execution.correlation_id,
                                payload_json={"saga_id": saga_id, "failed_step_index": index, "priority": "HIGH"},
                            ))
                        log.error("saga_compensation_failed", step=self.steps[index].name)
                        return "COMPENSATION_FAILED"
        with self.sessions.begin() as session:
            execution = session.get(SagaExecution, saga_id, with_for_update=True)
            execution.status = "ROLLED_BACK"
            letter = session.get(SagaDeadLetter, saga_id)
            if letter is not None:
                session.delete(letter)
        log.info("saga_rolled_back")
        return "ROLLED_BACK"

    def resume_failed_compensation(self, saga_id: str) -> str:
        with self.sessions.begin() as session:
            execution = session.get(SagaExecution, saga_id, with_for_update=True)
            letter = session.get(SagaDeadLetter, saga_id)
            if execution is None or execution.status != "COMPENSATION_FAILED" or letter is None:
                raise ValueError("Saga has no failed compensation to resume")
            execution.current_step = letter.failed_step_index + 1
            execution.status = "COMPENSATING"
        return self.run(saga_id)