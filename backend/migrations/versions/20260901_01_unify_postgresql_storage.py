"""Bring PostgreSQL governance storage into the shared Alembic history."""

from alembic import op

from migrations.postgresql_runner import apply_postgresql_storage_schema


revision = "20260901_01"
down_revision = "20260829_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply_postgresql_storage_schema()


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        raise RuntimeError(
            "PostgreSQL governance storage has no destructive automatic downgrade; "
            "restore a verified database backup instead."
        )
