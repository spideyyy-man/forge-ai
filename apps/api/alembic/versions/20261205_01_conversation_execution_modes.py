"""Add explicit CHAT/AGENT execution mode to conversations."""
from alembic import op
import sqlalchemy as sa

revision = "20261205_01"
down_revision = "20261204_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("execution_mode", sa.String(length=16), nullable=False, server_default="AGENT"),
    )


def downgrade() -> None:
    op.drop_column("conversations", "execution_mode")
