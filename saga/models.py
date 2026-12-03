"""Persistence models for onboarding and escalation sagas."""

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SagaExecution(Base):
    __tablename__ = "saga_executions"

    saga_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    workflow_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    current_step: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    error_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SagaStepLog(Base):
    __tablename__ = "saga_step_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    saga_id: Mapped[str] = mapped_column(ForeignKey("saga_executions.saga_id"), index=True)
    step_name: Mapped[str] = mapped_column(String(64), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SagaIdempotency(Base):
    __tablename__ = "saga_idempotency"

    idempotency_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    result_json: Mapped[dict] = mapped_column(JSON, nullable=False)


class OutboxEvent(Base):
    __tablename__ = "saga_outbox"

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SagaDeadLetter(Base):
    __tablename__ = "saga_dead_letters"

    saga_id: Mapped[str] = mapped_column(ForeignKey("saga_executions.saga_id"), primary_key=True)
    failed_step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    traceback: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProvisionedTarget(Base):
    __tablename__ = "saga_targets"

    target_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    saga_id: Mapped[str] = mapped_column(ForeignKey("saga_executions.saga_id"), unique=True)
    ip_address: Mapped[str] = mapped_column(String(45), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)


class ProbeSlot(Base):
    __tablename__ = "saga_probe_slots"

    target_id: Mapped[str] = mapped_column(ForeignKey("saga_targets.target_id"), primary_key=True)
    ip_address: Mapped[str] = mapped_column(String(45), nullable=False)
    active: Mapped[bool] = mapped_column(nullable=False, default=True)


class AlertRule(Base):
    __tablename__ = "saga_alert_rules"

    target_id: Mapped[str] = mapped_column(ForeignKey("saga_targets.target_id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(nullable=False, default=True)


class Incident(Base):
    __tablename__ = "saga_incidents"

    incident_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    target_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)


class ProcessedEvent(Base):
    __tablename__ = "saga_processed_events"
    __table_args__ = (UniqueConstraint("consumer", "event_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    consumer: Mapped[str] = mapped_column(String(64), nullable=False)
    event_id: Mapped[str] = mapped_column(String(36), nullable=False)