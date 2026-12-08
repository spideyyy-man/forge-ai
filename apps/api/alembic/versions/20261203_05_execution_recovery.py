"""Persist lease recovery history."""
from alembic import op
import sqlalchemy as sa

revision = "20261203_05"
down_revision = "20261203_04"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.add_column("agent_executions", sa.Column("recovery_count", sa.Integer(), server_default="0", nullable=False))
    op.add_column("agent_executions", sa.Column("last_recovered_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agent_executions", sa.Column("last_recovery_reason", sa.String(length=80), nullable=True))

def downgrade() -> None:
    op.drop_column("agent_executions", "last_recovery_reason")
    op.drop_column("agent_executions", "last_recovered_at")
    op.drop_column("agent_executions", "recovery_count")
