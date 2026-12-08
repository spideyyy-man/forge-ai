"""Add workflow supervision and interruption assessment metadata."""
from alembic import op
import sqlalchemy as sa

revision = "20261203_06"
down_revision = "20261203_05"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.add_column("agent_executions", sa.Column("workflow_heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agent_executions", sa.Column("workflow_phase", sa.String(length=80), nullable=True))
    op.add_column("agent_executions", sa.Column("workflow_instance_id", sa.String(length=64), nullable=True))
    op.add_column("agent_executions", sa.Column("workflow_interrupted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agent_executions", sa.Column("resume_safety", sa.String(length=80), nullable=True))
    op.add_column("agent_executions", sa.Column("last_checkpoint_id", sa.String(length=200), nullable=True))
    op.add_column("agent_executions", sa.Column("in_flight_tool_call_id", sa.String(length=200), nullable=True))
    op.create_index("ix_agent_executions_workflow_heartbeat_at", "agent_executions", ["workflow_heartbeat_at"])

def downgrade() -> None:
    op.drop_index("ix_agent_executions_workflow_heartbeat_at", table_name="agent_executions")
    for column in ("in_flight_tool_call_id", "last_checkpoint_id", "resume_safety", "workflow_interrupted_at", "workflow_instance_id", "workflow_phase", "workflow_heartbeat_at"):
        op.drop_column("agent_executions", column)
