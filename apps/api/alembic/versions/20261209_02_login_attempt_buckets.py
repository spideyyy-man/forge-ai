"""Add persistent shared login throttling buckets."""

import sqlalchemy as sa

from alembic import op

revision = "20261209_02"
down_revision = "20261209_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "login_attempt_buckets",
        sa.Column("bucket_key", sa.String(length=64), primary_key=True),
        sa.Column("failed_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("window_started_at", sa.BigInteger(), nullable=False),
        sa.Column("locked_until", sa.BigInteger(), nullable=True),
    )
    op.create_index(
        "ix_login_attempt_buckets_window_started_at",
        "login_attempt_buckets",
        ["window_started_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_login_attempt_buckets_window_started_at", table_name="login_attempt_buckets")
    op.drop_table("login_attempt_buckets")
