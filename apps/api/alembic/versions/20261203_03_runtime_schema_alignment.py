"""Ensure runtime-created ORM tables exist in migration-only deployments.

AgentRun and ApprovalPolicy predate this migration but were omitted from the
initial Alembic schema. Development startup masked the gap with metadata.create_all().
"""
from alembic import op
import sqlalchemy as sa

revision = "20261203_03"
down_revision = "20261203_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())

    if "agent_runs" not in existing:
        op.create_table(
            "agent_runs",
            sa.Column("conversation_id", sa.Uuid(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column(
                "status",
                sa.Enum(
                    "RUNNING", "COMPLETED", "CANCELLED", "FAILED",
                    name="agentrunstatus", native_enum=False,
                ),
                nullable=False,
            ),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("events", sa.JSON(), nullable=False),
            sa.Column("modified_files", sa.JSON(), nullable=False),
            sa.Column("executed_commands", sa.JSON(), nullable=False),
            sa.Column("verification_passed", sa.Boolean(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("final_text", sa.Text(), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_agent_runs_id", "agent_runs", ["id"])
        op.create_index("ix_agent_runs_conversation_id", "agent_runs", ["conversation_id"], unique=True)
        op.create_index("ix_agent_runs_user_id", "agent_runs", ["user_id"])
        op.create_index("ix_agent_runs_status", "agent_runs", ["status"])

    if "approval_policies" not in existing:
        op.create_table(
            "approval_policies",
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("modes", sa.JSON(), nullable=False),
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_approval_policies_id", "approval_policies", ["id"])
        op.create_index("ix_approval_policies_user_id", "approval_policies", ["user_id"], unique=True)


def downgrade() -> None:
    # These tables existed in the ORM before this migration and may have been
    # provisioned by metadata.create_all() before Alembic was introduced.
    # Preserve them on downgrade rather than risk deleting existing user data.
    pass
