"""Add governed skill candidate and observation tables."""

from alembic import op

from app.db.base import Base
from app.domain.talent_profile import profile as profile_models  # noqa: F401
from app.domain.talent_profile import skill_governance as skill_models  # noqa: F401

revision = "20260826_01"
down_revision = "20260805_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.tables["skill_sync_batches"].create(op.get_bind(), checkfirst=True)
    Base.metadata.tables["skill_candidates"].create(op.get_bind(), checkfirst=True)
    Base.metadata.tables["skill_observations"].create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    op.drop_table("skill_observations")
    op.drop_table("skill_candidates")
    op.drop_table("skill_sync_batches")
