"""Preserve manual JD corrections and their audit trail across snapshot writes."""

from alembic import op


revision = "20261111_02"
down_revision = "20261111_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    # Snapshot replacement may briefly remove a JD row with the same record ID.
    op.execute("""
        CREATE TABLE core.jd_library_edits (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            record_id TEXT NOT NULL,
            field TEXT NOT NULL CHECK (field IN ('title', 'company', 'city')),
            before_value TEXT,
            after_value TEXT NOT NULL,
            reason TEXT NOT NULL,
            changed_by TEXT NOT NULL,
            changed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
        )
    """)
    op.execute("""
        CREATE INDEX ix_jd_library_edits_latest
        ON core.jd_library_edits (record_id, field, id DESC)
    """)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        raise RuntimeError("Restore a verified backup before removing the JD edit audit trail.")
