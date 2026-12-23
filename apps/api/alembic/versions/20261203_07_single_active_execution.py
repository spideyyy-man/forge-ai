"""Enforce one active execution generation per conversation."""
from alembic import op
import sqlalchemy as sa

revision = "20261203_07"
down_revision = "20261203_06"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PostgreSQL enforces VARCHAR length: the column was sized for 'CANCELLED' (9).
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column("agent_executions", "status", type_=sa.String(11),
                        existing_type=sa.String(9), existing_nullable=False)

    # Quarantine older duplicate RUNNING generations before enforcing uniqueness.
    op.execute(sa.text("""
        WITH ranked AS (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY conversation_id
                       ORDER BY started_at DESC, created_at DESC, id DESC
                   ) AS generation_rank
            FROM agent_executions
            WHERE status = 'RUNNING'
        )
        UPDATE agent_executions
        SET status = 'INTERRUPTED',
            completed_at = CURRENT_TIMESTAMP,
            workflow_interrupted_at = CURRENT_TIMESTAMP,
            workflow_phase = 'INTERRUPTED_DUPLICATE',
            resume_safety = CASE
                WHEN in_flight_tool_call_id IS NOT NULL THEN 'REVIEW_REQUIRED'
                ELSE 'INSPECTION_ONLY'
            END,
            recovery_count = recovery_count + 1,
            last_recovered_at = CURRENT_TIMESTAMP,
            last_recovery_reason = 'duplicate_active_execution',
            assigned_device_id = NULL,
            lease_token_hash = NULL,
            lease_expires_at = NULL,
            assignment_message_id = NULL,
            accepted_at = NULL,
            last_heartbeat_at = NULL,
            workflow_heartbeat_at = NULL
        WHERE id IN (SELECT id FROM ranked WHERE generation_rank > 1)
    """))
    op.create_index(
        "uq_agent_executions_one_running_per_conversation",
        "agent_executions", ["conversation_id"], unique=True,
        sqlite_where=sa.text("status = 'RUNNING'"),
        postgresql_where=sa.text("status = 'RUNNING'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_agent_executions_one_running_per_conversation",
        table_name="agent_executions",
    )
