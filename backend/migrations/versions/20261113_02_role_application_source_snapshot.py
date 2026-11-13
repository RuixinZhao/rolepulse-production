"""Store the source candidate and evidence snapshot captured at submission."""
import sqlalchemy as sa
from alembic import op

revision = "20261113_02"
down_revision = "20261111_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("role_application", sa.Column("source_candidate_id", sa.String(100), nullable=True))
    op.add_column("role_application", sa.Column("source_snapshot_json", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("role_application", "source_snapshot_json")
    op.drop_column("role_application", "source_candidate_id")
