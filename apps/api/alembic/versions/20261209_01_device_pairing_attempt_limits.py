"""Persist failed device-pairing attempts and temporary lockouts."""
from alembic import op
import sqlalchemy as sa

revision = "20261209_01"
down_revision = "20261205_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "devices",
        sa.Column("pairing_failed_attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "devices",
        sa.Column("pairing_locked_until", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("devices", "pairing_locked_until")
    op.drop_column("devices", "pairing_failed_attempts")
