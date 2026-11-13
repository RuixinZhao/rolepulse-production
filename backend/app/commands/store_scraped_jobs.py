"""Store a historical crawler JSON snapshot in Neo4j."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
from typing import Any

from app.core.config import settings
from app.db.neo4j import create_neo4j_driver
from app.repositories.data_governance.neo4j_job_postings import (
    Neo4jJobPostingRepository,
)
from app.services.data_governance.graph_ingestion import (
    KnowledgeGraphIngestionService,
)


def _parse_datetime(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected an ISO-8601 datetime") from error


def _load_records(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        records = payload
    elif isinstance(payload, dict) and isinstance(payload.get("records"), list):
        records = payload["records"]
    else:
        raise ValueError("input must be a JSON array or an object with a records array")
    if not all(isinstance(record, dict) for record in records):
        raise ValueError("every crawler record must be a JSON object")
    return records


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Persist crawler JobPosting records as an evidence graph in Neo4j.",
    )
    parser.add_argument("input", type=Path, help="JSON file produced by the job crawlers")
    parser.add_argument(
        "--batch-id",
        required=True,
        help="Unique id for this crawl run; reuse it only when retrying that run",
    )
    parser.add_argument(
        "--observed-at",
        type=_parse_datetime,
        help=(
            "ISO-8601 crawl observation time with timezone; "
            "defaults to the current UTC time"
        ),
    )
    parser.add_argument("--crawler-version", help="Optional crawler build or commit id")
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    records = _load_records(arguments.input)
    driver = create_neo4j_driver(settings)
    try:
        repository = Neo4jJobPostingRepository(driver, settings.neo4j_database)
        result = KnowledgeGraphIngestionService(repository).ingest(
            records,
            batch_id=arguments.batch_id,
            observed_at=arguments.observed_at,
            crawler_version=arguments.crawler_version,
        )
    finally:
        driver.close()
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"graph ingestion failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
