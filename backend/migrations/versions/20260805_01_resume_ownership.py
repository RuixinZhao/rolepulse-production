"""Associate uploaded resumes with authenticated users."""

import sqlalchemy as sa
from alembic import op

revision = "20260805_01"
down_revision = "20260730_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "resumes",
        sa.Column("owner_id", sa.String(length=36), nullable=True),
    )
    op.create_index(
        op.f("ix_resumes_owner_id"),
        "resumes",
        ["owner_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_resumes_owner_id"), table_name="resumes")
    op.drop_column("resumes", "owner_id")
