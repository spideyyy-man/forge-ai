"""Keep imported skills in the database."""

import sqlalchemy as sa

from alembic import op

revision = "20261227_01"
down_revision = "20261224_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "imported_skills",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("skill_id", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=True),
        sa.Column("license", sa.Text(), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("files", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "skill_id", name="uq_imported_skills_user_skill"),
    )
    for column in ("id", "user_id"):
        op.create_index(f"ix_imported_skills_{column}", "imported_skills", [column])


def downgrade() -> None:
    op.drop_table("imported_skills")
