"""Create the standalone saga tables."""

from alembic import op
import sqlalchemy as sa

revision = "saga_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "saga_executions",
        sa.Column("saga_id", sa.String(36), primary_key=True),
        sa.Column("correlation_id", sa.String(128), nullable=False),
        sa.Column("workflow_type", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("current_step", sa.Integer(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("error_reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_saga_executions_correlation_id", "saga_executions", ["correlation_id"])
    op.create_table(
        "saga_step_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("saga_id", sa.String(36), sa.ForeignKey("saga_executions.saga_id"), nullable=False),
        sa.Column("step_name", sa.String(64), nullable=False),
        sa.Column("direction", sa.String(16), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_saga_step_logs_saga_id", "saga_step_logs", ["saga_id"])
    op.create_table(
        "saga_idempotency",
        sa.Column("idempotency_key", sa.String(160), primary_key=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
    )
    op.create_table(
        "saga_outbox",
        sa.Column("event_id", sa.String(36), primary_key=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("correlation_id", sa.String(128), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_saga_outbox_event_type", "saga_outbox", ["event_type"])
    op.create_index("ix_saga_outbox_correlation_id", "saga_outbox", ["correlation_id"])
    op.create_table(
        "saga_dead_letters",
        sa.Column("saga_id", sa.String(36), sa.ForeignKey("saga_executions.saga_id"), primary_key=True),
        sa.Column("failed_step_index", sa.Integer(), nullable=False),
        sa.Column("traceback", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "saga_targets",
        sa.Column("target_id", sa.String(64), primary_key=True),
        sa.Column("saga_id", sa.String(36), sa.ForeignKey("saga_executions.saga_id"), nullable=False, unique=True),
        sa.Column("ip_address", sa.String(45), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
    )
    op.create_table(
        "saga_probe_slots",
        sa.Column("target_id", sa.String(64), sa.ForeignKey("saga_targets.target_id"), primary_key=True),
        sa.Column("ip_address", sa.String(45), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "saga_alert_rules",
        sa.Column("target_id", sa.String(64), sa.ForeignKey("saga_targets.target_id"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "saga_incidents",
        sa.Column("incident_id", sa.String(36), primary_key=True),
        sa.Column("target_id", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
    )
    op.create_table(
        "saga_processed_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("consumer", sa.String(64), nullable=False),
        sa.Column("event_id", sa.String(36), nullable=False),
        sa.UniqueConstraint("consumer", "event_id"),
    )


def downgrade():
    for table in (
        "saga_processed_events", "saga_incidents", "saga_alert_rules", "saga_probe_slots",
        "saga_targets", "saga_dead_letters", "saga_outbox", "saga_idempotency",
        "saga_step_logs", "saga_executions",
    ):
        op.drop_table(table)