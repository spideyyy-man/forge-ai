"""Add runtime assignment, versioned protocol, and renewable execution leases."""
from alembic import op
import sqlalchemy as sa

revision = "20261203_04"
down_revision = "20261203_03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_executions", sa.Column("assigned_device_id", sa.Uuid(), nullable=True))
    op.add_column("agent_executions", sa.Column("lease_token_hash", sa.String(length=64), nullable=True))
    op.add_column("agent_executions", sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agent_executions", sa.Column("lease_attempt", sa.Integer(), server_default="0", nullable=False))
    op.add_column("agent_executions", sa.Column("protocol_version", sa.Integer(), server_default="1", nullable=False))
    op.add_column("agent_executions", sa.Column("assignment_message_id", sa.String(length=64), nullable=True))
    op.add_column("agent_executions", sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agent_executions", sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_agent_executions_assigned_device_id", "agent_executions", ["assigned_device_id"])
    op.create_index("ix_agent_executions_lease_expires_at", "agent_executions", ["lease_expires_at"])
    op.create_index(
        "uq_agent_executions_assignment_message_id",
        "agent_executions", ["assignment_message_id"], unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_agent_executions_assignment_message_id", table_name="agent_executions")
    op.drop_index("ix_agent_executions_lease_expires_at", table_name="agent_executions")
    op.drop_index("ix_agent_executions_assigned_device_id", table_name="agent_executions")
    op.drop_column("agent_executions", "last_heartbeat_at")
    op.drop_column("agent_executions", "accepted_at")
    op.drop_column("agent_executions", "assignment_message_id")
    op.drop_column("agent_executions", "protocol_version")
    op.drop_column("agent_executions", "lease_attempt")
    op.drop_column("agent_executions", "lease_expires_at")
    op.drop_column("agent_executions", "lease_token_hash")
    op.drop_column("agent_executions", "assigned_device_id")
