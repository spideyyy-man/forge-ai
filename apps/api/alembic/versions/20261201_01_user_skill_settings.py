"""Add user settings for global skill preferences and trust review."""
from alembic import op
import sqlalchemy as sa

revision = "20261201_01"
down_revision = "035d8f87fc54"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("settings", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))


def downgrade() -> None:
    op.drop_column("users", "settings")
