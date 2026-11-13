"""Keep manual JD lifecycle state independent of replaceable ingestion snapshots."""

from alembic import op


revision = "20261111_01"
down_revision = "20261110_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    # The stable record ID survives deletion and reinsertion of the task snapshot.
    op.execute("""
        CREATE TABLE core.jd_library_status (
            record_id TEXT PRIMARY KEY,
            status TEXT NOT NULL CHECK (status IN ('active', 'archived')),
            reason TEXT NOT NULL,
            changed_by TEXT NOT NULL,
            changed_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE VIEW core.active_normalized_jds AS
        SELECT jd.* FROM core.normalized_jds jd
        WHERE NOT EXISTS (
            SELECT 1 FROM core.jd_library_status status
            WHERE status.record_id = jd.record_id AND status.status = 'archived'
        )
    """)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        raise RuntimeError("Restore a verified backup before removing JD lifecycle state.")
