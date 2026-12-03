"""Add the user-scoped registered agent control plane."""
from alembic import op
import sqlalchemy as sa

revision = "20261203_01"
down_revision = "20261201_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "registered_agents",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("agent_key", sa.String(length=80), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("adapter_type", sa.String(length=40), nullable=False),
        sa.Column("adapter_version", sa.String(length=40), nullable=False),
        sa.Column(
            "status",
            sa.Enum("REGISTERED", "AVAILABLE", "BUSY", "UNAVAILABLE", "DISABLED",
                    name="registeredagentstatus", native_enum=False),
            nullable=False,
        ),
        sa.Column("capabilities", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("runtime_info", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "agent_key", name="uq_registered_agent_user_key"),
    )
    op.create_index("ix_registered_agents_user_id", "registered_agents", ["user_id"])
    op.create_index("ix_registered_agents_status", "registered_agents", ["status"])


def downgrade() -> None:
    op.drop_index("ix_registered_agents_status", table_name="registered_agents")
    op.drop_index("ix_registered_agents_user_id", table_name="registered_agents")
    op.drop_table("registered_agents")
