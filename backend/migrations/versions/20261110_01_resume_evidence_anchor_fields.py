"""Add evidence-anchor fields to persisted resume profiles."""

import sqlalchemy as sa
from alembic import op


revision = "20261110_01"
down_revision = "20260901_03"
branch_labels = None
depends_on = None


EVIDENCE_COLUMNS = (
    "source_blocks",
    "parse_diagnostics",
    "unclassified_blocks",
)


def upgrade() -> None:
    for name in EVIDENCE_COLUMNS:
        op.add_column(
            "resume_profiles",
            sa.Column(name, sa.JSON(), nullable=False, server_default="[]"),
        )


def downgrade() -> None:
    for name in reversed(EVIDENCE_COLUMNS):
        op.drop_column("resume_profiles", name)
