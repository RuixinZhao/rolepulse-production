from types import SimpleNamespace

from sqlalchemy import Column, MetaData, String, Table, create_engine

import app.db.session as db_session
from app.db.session import _require_migrated_schema


def test_postgresql_readiness_rejects_non_postgresql_url() -> None:
    from scripts.check_postgresql_readiness import check_database_url

    try:
        check_database_url("sqlite:///:memory:")
    except ValueError as error:
        assert "postgresql" in str(error)
    else:
        raise AssertionError("SQLite must not pass PostgreSQL readiness validation")


def test_migrated_schema_guard_requires_alembic_version() -> None:
    engine = create_engine("sqlite://")
    try:
        try:
            _require_migrated_schema(engine)
        except RuntimeError as error:
            assert "alembic upgrade head" in str(error)
        else:
            raise AssertionError("An unmigrated schema must be rejected")
    finally:
        engine.dispose()


def test_migrated_schema_guard_reports_missing_columns(monkeypatch) -> None:
    engine = create_engine("sqlite://")
    expected_metadata = MetaData()
    Table(
        "alembic_version",
        expected_metadata,
        Column("version_num", String(32), primary_key=True),
    )
    Table(
        "resume_profiles",
        expected_metadata,
        Column("id", String(40), primary_key=True),
        Column("source_blocks", String, nullable=False),
    )

    existing_metadata = MetaData()
    Table(
        "alembic_version",
        existing_metadata,
        Column("version_num", String(32), primary_key=True),
    )
    Table(
        "resume_profiles",
        existing_metadata,
        Column("id", String(40), primary_key=True),
    )
    existing_metadata.create_all(engine)
    monkeypatch.setattr(
        db_session, "Base", SimpleNamespace(metadata=expected_metadata)
    )

    try:
        try:
            _require_migrated_schema(engine)
        except RuntimeError as error:
            assert "resume_profiles.source_blocks" in str(error)
        else:
            raise AssertionError("A table with missing columns must be rejected")
    finally:
        engine.dispose()
