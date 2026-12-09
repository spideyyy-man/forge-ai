"""Add durable device transport inbox and outbox receipts."""
from alembic import op
import sqlalchemy as sa

revision = "20261209_03"
down_revision = "20261209_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "device_transport_messages",
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("direction", sa.String(length=8), nullable=False),
        sa.Column("message_id", sa.String(length=64), nullable=False),
        sa.Column("message_type", sa.String(length=80), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("encrypted_payload", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("replay_safe", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_id", "direction", "message_id", name="uq_device_transport_message"),
    )
    op.create_index("ix_device_transport_messages_id", "device_transport_messages", ["id"])
    op.create_index("ix_device_transport_pending", "device_transport_messages", ["device_id", "direction", "status"])


def downgrade() -> None:
    op.drop_index("ix_device_transport_pending", table_name="device_transport_messages")
    op.drop_index("ix_device_transport_messages_id", table_name="device_transport_messages")
    op.drop_table("device_transport_messages")
