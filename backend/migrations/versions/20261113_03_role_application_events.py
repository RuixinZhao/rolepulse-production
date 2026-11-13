"""Add append-only application action history."""
import sqlalchemy as sa
from alembic import op

revision = "20261113_03"
down_revision = "20261113_02"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table("role_application_event",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("application_id", sa.String(36), sa.ForeignKey("role_application.id"), nullable=False),
        sa.Column("action", sa.String(24), nullable=False),
        sa.Column("prior_status", sa.String(24), nullable=True),
        sa.Column("next_status", sa.String(24), nullable=False),
        sa.Column("actor_user_id", sa.String(36), nullable=False),
        sa.Column("actor_name", sa.String(80), nullable=False),
        sa.Column("actor_role", sa.String(32), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("submission_snapshot_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_role_application_event_application_id", "role_application_event", ["application_id"])

def downgrade() -> None:
    op.drop_index("ix_role_application_event_application_id", table_name="role_application_event")
    op.drop_table("role_application_event")
