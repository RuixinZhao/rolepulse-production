"""Add metadata used to rank verified learning resources for RAG."""

import sqlalchemy as sa
from alembic import op

revision = "20260829_01"
down_revision = "20260826_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("learning_resources", sa.Column("description", sa.String(2000), nullable=False, server_default=""))
    op.add_column("learning_resources", sa.Column("covered_skill_ids", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("learning_resources", sa.Column("prerequisite_skill_ids", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("learning_resources", sa.Column("quality_score", sa.Float(), nullable=False, server_default="0.5"))
    op.add_column("learning_resources", sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for name in ("last_verified_at", "quality_score", "prerequisite_skill_ids", "covered_skill_ids", "description"):
        op.drop_column("learning_resources", name)
