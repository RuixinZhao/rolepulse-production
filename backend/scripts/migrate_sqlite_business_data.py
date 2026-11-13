"""Idempotently migrate legacy SQLite business records into PostgreSQL.

The script intentionally excludes ``talent_jobs``, ``talent_job_versions`` and
``capability_models`` because the PostgreSQL matching catalogue is the newer,
governed source of truth.  It keeps the old SQLite file untouched so it remains
an auditable rollback backup after the migration.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import MetaData, Table, create_engine, inspect, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.sql.sqltypes import JSON

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings


# Parents always precede their dependent records.  The current PostgreSQL
# catalogue remains authoritative, so its job/version/capability tables are
# deliberately not copied from the old 12-role SQLite snapshot.
TABLE_ORDER = (
    "auth_user",
    "skill_catalog",
    "learning_resources",
    "skill_relations",
    "skill_sync_batches",
    "skill_candidates",
    "skill_observations",
    "resumes",
    "resume_parse_tasks",
    "resume_profiles",
    "profile_revisions",
    "match_results",
    "path_plans",
    "path_simulations",
    "role_application",
    "jd_analyses",
    "talent_reports",
    "auth_session",
    "login_audit",
)


@dataclass
class MigrationSummary:
    source_rows: dict[str, int] = field(default_factory=dict)
    inserted_rows: dict[str, int] = field(default_factory=dict)
    skipped_rows: dict[str, int] = field(default_factory=dict)
    normalized_resume_paths: int = 0

    def add(self, table: str, source: int, inserted: int) -> None:
        self.source_rows[table] = source
        self.inserted_rows[table] = inserted
        self.skipped_rows[table] = source - inserted


def _validate_postgresql_url(database_url: str) -> None:
    if make_url(database_url).get_backend_name() != "postgresql":
        raise ValueError("BACKEND_DATABASE_URL must use PostgreSQL for this migration.")


def _sqlite_connection(source_path: Path) -> sqlite3.Connection:
    if not source_path.is_file():
        raise FileNotFoundError(f"SQLite source does not exist: {source_path}")
    connection = sqlite3.connect(
        f"file:{source_path.resolve().as_posix()}?mode=ro",
        uri=True,
    )
    connection.row_factory = sqlite3.Row
    return connection


def _source_tables(connection: sqlite3.Connection) -> set[str]:
    return {
        str(row[0])
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


def _rows(connection: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    return [dict(row) for row in connection.execute(f'SELECT * FROM "{table}"')]


def _decode_json_columns(record: dict[str, Any], target: Table) -> dict[str, Any]:
    normalized = dict(record)
    for column in target.columns:
        value = normalized.get(column.name)
        if isinstance(column.type, JSON) and isinstance(value, str):
            try:
                normalized[column.name] = json.loads(value)
            except json.JSONDecodeError:
                # Preserve legacy malformed JSON as text only when the target
                # column is not JSON-compatible.  JSON columns must receive
                # valid values, so fail clearly rather than corrupting data.
                raise ValueError(
                    f"{target.name}.{column.name} contains invalid JSON in the SQLite source."
                ) from None
    return normalized


def _find_existing_user_id(connection: Any, table: Table, row: dict[str, Any]) -> str | None:
    for identity_column in ("email_hash", "phone_hash"):
        value = row.get(identity_column)
        if value:
            existing = connection.execute(
                select(table.c.id).where(table.c[identity_column] == value)
            ).scalar_one_or_none()
            if existing is not None:
                return str(existing)
    return None


def _migrate_users(
    source: sqlite3.Connection,
    target_connection: Any,
    target_table: Table,
    summary: MigrationSummary,
    dry_run: bool,
) -> dict[str, str]:
    rows = _rows(source, "auth_user")
    user_ids: dict[str, str] = {}
    inserted = 0
    for row in rows:
        source_id = str(row["id"])
        existing_id = target_connection.execute(
            select(target_table.c.id).where(target_table.c.id == source_id)
        ).scalar_one_or_none()
        if existing_id is None:
            existing_id = _find_existing_user_id(target_connection, target_table, row)
        if existing_id is None and not dry_run:
            result = target_connection.execute(
                postgresql_insert(target_table).values(row).on_conflict_do_nothing()
            )
            inserted += int(result.rowcount or 0)
            existing_id = target_connection.execute(
                select(target_table.c.id).where(target_table.c.id == source_id)
            ).scalar_one_or_none() or _find_existing_user_id(target_connection, target_table, row)
        user_ids[source_id] = str(existing_id or source_id)
    summary.add("auth_user", len(rows), inserted)
    return user_ids


def _normalize_resume_path(value: Any) -> tuple[Any, bool]:
    if not isinstance(value, str) or not value:
        return value, False
    path = Path(value)
    if not path.is_absolute():
        return value, False
    storage_dir = (ROOT / "storage" / "resumes").resolve()
    try:
        path.resolve().relative_to(storage_dir)
    except ValueError:
        return value, False
    return f"storage/resumes/{path.name}", True


def _remap_owner_ids(row: dict[str, Any], user_ids: dict[str, str]) -> dict[str, Any]:
    remapped = dict(row)
    for column in ("owner_id", "user_id"):
        value = remapped.get(column)
        if value is not None:
            remapped[column] = user_ids.get(str(value), value)
    return remapped


def _source_resume_file(raw_path: Any) -> Path | None:
    if not isinstance(raw_path, str) or not raw_path:
        return None
    path = Path(raw_path)
    return path if path.is_absolute() else ROOT / path


def _preserve_duplicate_resume_path(
    target_connection: Any,
    target_table: Table,
    row: dict[str, Any],
    original_path: Any,
    dry_run: bool,
) -> dict[str, Any]:
    """Give legacy duplicate uploads unique managed paths without dropping profiles."""
    stored_path = row.get("stored_path")
    if not isinstance(stored_path, str) or not stored_path:
        return row
    existing_id = target_connection.execute(
        select(target_table.c.id).where(target_table.c.stored_path == stored_path)
    ).scalar_one_or_none()
    if existing_id is None or str(existing_id) == str(row.get("id")):
        return row

    filename = Path(stored_path).name
    duplicate_path = f"storage/resumes/{row['id']}_{filename}"
    adjusted = dict(row)
    adjusted["stored_path"] = duplicate_path
    source_file = _source_resume_file(original_path)
    destination = ROOT / duplicate_path
    if not dry_run and source_file is not None and source_file.is_file():
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists():
            shutil.copy2(source_file, destination)
    return adjusted


def _insert_rows(
    target_connection: Any,
    table: Table,
    rows: Iterable[dict[str, Any]],
    dry_run: bool,
) -> int:
    prepared = list(rows)
    if not prepared or dry_run:
        return 0
    inserted = 0
    for start in range(0, len(prepared), 100):
        result = target_connection.execute(
            postgresql_insert(table)
            .values(prepared[start : start + 100])
            .on_conflict_do_nothing()
        )
        inserted += int(result.rowcount or 0)
    return inserted


def _drop_rows_with_missing_parents(
    target_connection: Any,
    metadata: MetaData,
    table: Table,
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Exclude legacy orphan rows that PostgreSQL correctly rejects.

    SQLite historically allowed some records to survive after their parent was
    deleted.  Those records cannot be used by the application and must not
    make an otherwise valid migration fail.
    """
    retained = rows
    for foreign_key in table.foreign_key_constraints:
        if len(foreign_key.column_keys) != 1 or len(foreign_key.elements) != 1:
            continue
        local_column = foreign_key.column_keys[0]
        referred = foreign_key.elements[0].column
        parent = Table(referred.table.name, metadata, autoload_with=target_connection)
        values = {row[local_column] for row in retained if row.get(local_column) is not None}
        if not values:
            continue
        existing = set(target_connection.execute(
            select(parent.c[referred.name]).where(parent.c[referred.name].in_(values))
        ).scalars())
        retained = [
            row for row in retained
            if row.get(local_column) is None or row[local_column] in existing
        ]
    return retained


def migrate(source_path: Path, database_url: str, dry_run: bool = False) -> MigrationSummary:
    _validate_postgresql_url(database_url)
    source = _sqlite_connection(source_path)
    target_engine: Engine = create_engine(database_url, pool_pre_ping=True)
    summary = MigrationSummary()
    try:
        source_tables = _source_tables(source)
        target_tables = set(inspect(target_engine).get_table_names())
        metadata = MetaData()
        with target_engine.begin() as target_connection:
            users_table = Table("auth_user", metadata, autoload_with=target_connection)
            user_ids = _migrate_users(source, target_connection, users_table, summary, dry_run)

            for table_name in TABLE_ORDER[1:]:
                if table_name not in source_tables:
                    continue
                if table_name not in target_tables:
                    raise RuntimeError(f"PostgreSQL is missing expected table: {table_name}")
                target_table = Table(table_name, metadata, autoload_with=target_connection)
                source_rows = _rows(source, table_name)
                target_columns = set(target_table.c.keys())
                prepared_rows: list[dict[str, Any]] = []
                for row in source_rows:
                    compatible = {key: value for key, value in row.items() if key in target_columns}
                    compatible = _remap_owner_ids(compatible, user_ids)
                    if table_name == "resumes":
                        original_path = compatible.get("stored_path")
                        compatible["stored_path"], normalized = _normalize_resume_path(
                            compatible.get("stored_path")
                        )
                        summary.normalized_resume_paths += int(normalized)
                        compatible = _preserve_duplicate_resume_path(
                            target_connection,
                            target_table,
                            compatible,
                            original_path,
                            dry_run,
                        )
                    prepared_rows.append(_decode_json_columns(compatible, target_table))
                prepared_rows = _drop_rows_with_missing_parents(
                    target_connection, metadata, target_table, prepared_rows
                )
                summary.add(table_name, len(source_rows), _insert_rows(
                    target_connection, target_table, prepared_rows, dry_run
                ))
    finally:
        source.close()
        target_engine.dispose()
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=ROOT / "data" / "jobgraph.db",
        help="Legacy SQLite database path (read-only).",
    )
    parser.add_argument(
        "--database-url",
        default=settings.database_url,
        help="Target PostgreSQL URL; defaults to BACKEND_DATABASE_URL.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate and report without writing PostgreSQL.")
    args = parser.parse_args()

    summary = migrate(args.source, args.database_url, args.dry_run)
    mode = "DRY RUN" if args.dry_run else "MIGRATED"
    print(mode)
    for table in TABLE_ORDER:
        if table in summary.source_rows:
            print(
                f"{table}: source={summary.source_rows[table]} "
                f"inserted={summary.inserted_rows[table]} "
                f"skipped={summary.skipped_rows[table]}"
            )
    print(f"normalized_resume_paths={summary.normalized_resume_paths}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
