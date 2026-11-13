"""Add human-editable prototype definitions with revision history."""
import sqlalchemy as sa
from alembic import op

revision = "20261113_05"
down_revision = "20261113_04"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "prototype_definition",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column("source_candidate_id", sa.String(80), nullable=False),
        sa.Column("source_snapshot", sa.JSON(), nullable=False),
        sa.Column("source_fingerprint", sa.String(64), nullable=False),
        sa.Column("overrides", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_prototype_definition_source_candidate_id", "prototype_definition", ["source_candidate_id"], unique=True)
    op.create_table(
        "prototype_definition_revision",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("prototype_id", sa.String(80), sa.ForeignKey("prototype_definition.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(24), nullable=False),
        sa.Column("actor_id", sa.String(36), nullable=True),
        sa.Column("actor_name", sa.String(80), nullable=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_prototype_definition_revision_prototype_id", "prototype_definition_revision", ["prototype_id"])


def downgrade():
    op.drop_index("ix_prototype_definition_revision_prototype_id", table_name="prototype_definition_revision")
    op.drop_table("prototype_definition_revision")
    op.drop_index("ix_prototype_definition_source_candidate_id", table_name="prototype_definition")
    op.drop_table("prototype_definition")
