"""Persist evolution review candidates."""
from alembic import op
import sqlalchemy as sa

revision = "20261113_04"
down_revision = "20261113_03"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "evolution_review_candidate",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column("role_id", sa.String(128), nullable=False),
        sa.Column("role_name", sa.String(255), nullable=False),
        sa.Column("skill_name", sa.String(255), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("source_run_id", sa.String(80)),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("reasons", sa.JSON(), nullable=False),
        sa.Column("reviewer_id", sa.String(36)),
        sa.Column("reviewer_name", sa.String(80)),
        sa.Column("review_note", sa.Text()),
        sa.Column("graph_id", sa.String(160)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_evolution_review_candidate_role_id", "evolution_review_candidate", ["role_id"])
    op.create_index("ix_evolution_review_candidate_status", "evolution_review_candidate", ["status"])

def downgrade():
    op.drop_index("ix_evolution_review_candidate_status", table_name="evolution_review_candidate")
    op.drop_index("ix_evolution_review_candidate_role_id", table_name="evolution_review_candidate")
    op.drop_table("evolution_review_candidate")
