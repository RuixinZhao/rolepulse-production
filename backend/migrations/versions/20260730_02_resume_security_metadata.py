"""Add resumable file integrity and security-check metadata."""

import sqlalchemy as sa
from alembic import op

revision = "20260730_02"
down_revision = "20260730_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("resumes", sa.Column("sha256", sa.String(length=64), nullable=True))
    op.add_column(
        "resumes", sa.Column("security_scan_status", sa.String(length=32), nullable=True)
    )
    op.add_column("resumes", sa.Column("security_scan_details", sa.JSON(), nullable=True))
    op.create_index(op.f("ix_resumes_sha256"), "resumes", ["sha256"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_resumes_sha256"), table_name="resumes")
    op.drop_column("resumes", "security_scan_details")
    op.drop_column("resumes", "security_scan_status")
    op.drop_column("resumes", "sha256")
