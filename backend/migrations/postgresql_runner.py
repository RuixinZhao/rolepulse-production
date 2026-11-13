"""Run PostgreSQL-only governance SQL under the shared Alembic history."""

from __future__ import annotations

import re
from pathlib import Path

from alembic import op
from sqlalchemy import inspect


POSTGRESQL_SQL_DIR = Path(__file__).resolve().parent / "postgresql"
POSTGRESQL_SQL_FILES = (
    "001_init_jobgraph_storage.sql",
    "002_add_source_taxonomy.sql",
    "003_align_kg_schema.sql",
    "004_duplicate_governance_indexes.sql",
    "005_init_rag_schema.sql",
    "006_evidence_duplicate_governance.sql",
    "007_role_evolution_storage.sql",
    "008_role_normalization.sql",
)
_TRANSACTION_WRAPPER = re.compile(r"(?im)^\s*(?:BEGIN|COMMIT)\s*;\s*$")


def normalize_sql(sql: str) -> str:
    """Let Alembic own the transaction instead of nested SQL BEGIN/COMMIT."""
    return _TRANSACTION_WRAPPER.sub("", sql).strip()


def read_postgresql_sql(filename: str) -> str:
    if filename not in POSTGRESQL_SQL_FILES:
        raise ValueError(f"Unknown PostgreSQL migration file: {filename}")
    # Some historic Storage migrations were saved with a UTF-8 byte-order
    # mark.  PostgreSQL treats that marker as part of the first token, so
    # decode with ``utf-8-sig`` before submitting the script to Alembic.
    return normalize_sql((POSTGRESQL_SQL_DIR / filename).read_text(encoding="utf-8-sig"))


def apply_postgresql_storage_schema() -> None:
    """Apply the former Storage SQL files on PostgreSQL only.

    A pre-existing governance database already has ``core.normalized_jds``.
    Skipping the original bootstrap script makes onboarding idempotent while
    the following incremental scripts reconcile it to the current schema.
    """
    connection = op.get_bind()
    if connection.dialect.name != "postgresql":
        return

    table_exists = inspect(connection).has_table("normalized_jds", schema="core")
    filenames = POSTGRESQL_SQL_FILES[1:] if table_exists else POSTGRESQL_SQL_FILES
    for filename in filenames:
        op.execute(read_postgresql_sql(filename))
