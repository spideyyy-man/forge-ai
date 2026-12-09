"""Add explicit human resolution metadata to uncertain transport receipts."""
from alembic import op
import sqlalchemy as sa

revision = "20261209_04"
down_revision = "20261209_03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("device_transport_messages", sa.Column("resolution", sa.String(length=32), nullable=True))
    op.add_column("device_transport_messages", sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(
        "ix_device_transport_reconciliation",
        "device_transport_messages",
        ["status", "resolution", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_device_transport_reconciliation", table_name="device_transport_messages")
    op.drop_column("device_transport_messages", "resolved_at")
    op.drop_column("device_transport_messages", "resolution")
