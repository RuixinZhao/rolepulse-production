"""Verify that a primary PostgreSQL database is ready for the backend schema."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL, make_url


REQUIRED_MATCHING_TABLES = {
    "resumes",
    "resume_profiles",
    "talent_jobs",
    "talent_job_versions",
    "match_results",
}


BACKEND_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(BACKEND_ROOT / ".env", override=False)


def redact_database_url(url: URL) -> str:
    return url.render_as_string(hide_password=True)


def check_database_url(value: str) -> URL:
    url = make_url(value)
    if url.get_backend_name() != "postgresql":
        raise ValueError("BACKEND_DATABASE_URL must use the postgresql dialect")
    return url


def check_schema(database_url: str) -> tuple[str, set[str]]:
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            version = str(connection.scalar(text("SELECT version()")))
        table_names = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    return version, table_names


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=os.getenv("BACKEND_DATABASE_URL", ""),
        help="PostgreSQL primary database URL; defaults to BACKEND_DATABASE_URL.",
    )
    args = parser.parse_args()

    if not args.database_url:
        print("FAIL: BACKEND_DATABASE_URL is not configured.")
        return 2

    try:
        url = check_database_url(args.database_url)
        version, table_names = check_schema(args.database_url)
    except (ValueError, OSError) as error:
        print(f"FAIL: {error}")
        return 2
    except Exception as error:  # Connection errors vary between DBAPI platforms.
        print(f"FAIL: cannot connect to {redact_database_url(make_url(args.database_url))}: {error}")
        return 2

    missing_tables = sorted(REQUIRED_MATCHING_TABLES - table_names)
    has_migration_version = "alembic_version" in table_names
    print(f"OK: connected to {redact_database_url(url)}")
    print(f"OK: {version.splitlines()[0]}")
    if missing_tables or not has_migration_version:
        if missing_tables:
            print(f"FAIL: missing matching tables: {', '.join(missing_tables)}")
        if not has_migration_version:
            print("FAIL: Alembic version table is missing; run `alembic upgrade head`.")
        return 1

    print("OK: matching schema and Alembic version table are present.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
