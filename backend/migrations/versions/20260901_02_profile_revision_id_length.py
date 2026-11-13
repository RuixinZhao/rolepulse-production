"""Allow generated profile revision identifiers in PostgreSQL.

Revision IDs are generated as ``revision_{uuid4().hex}``, which is 41
characters and therefore cannot fit the original 40-character column.
"""

from alembic import op


revision = "20260901_02"
down_revision = "20260901_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE profile_revisions ALTER COLUMN id TYPE VARCHAR(64)")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE profile_revisions ALTER COLUMN id TYPE VARCHAR(40)")
