"""Transactional Neo4j repository for raw crawler evidence."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from typing import Any

from neo4j import Driver, ManagedTransaction

from app.domain.job_posting_graph import (
    BatchConflictError,
    GraphWriteResult,
    JobPostingGraphBatch,
)


SCHEMA_QUERIES = (
    """
    CREATE CONSTRAINT jobgraph_crawl_batch_id_unique IF NOT EXISTS
    FOR (node:CrawlBatch) REQUIRE node.id IS UNIQUE
    """,
    """
    CREATE CONSTRAINT jobgraph_evidence_id_unique IF NOT EXISTS
    FOR (node:Evidence) REQUIRE node.id IS UNIQUE
    """,
    """
    CREATE CONSTRAINT jobgraph_job_posting_id_unique IF NOT EXISTS
    FOR (node:JobPosting) REQUIRE node.id IS UNIQUE
    """,
    """
    CREATE CONSTRAINT jobgraph_job_id_unique IF NOT EXISTS
    FOR (node:Job) REQUIRE node.id IS UNIQUE
    """,
    """
    CREATE CONSTRAINT jobgraph_company_id_unique IF NOT EXISTS
    FOR (node:Company) REQUIRE node.id IS UNIQUE
    """,
    """
    CREATE CONSTRAINT jobgraph_source_id_unique IF NOT EXISTS
    FOR (node:Source) REQUIRE node.id IS UNIQUE
    """,
    """
    CREATE INDEX jobgraph_evidence_posting_key IF NOT EXISTS
    FOR (node:Evidence) ON (node.posting_key)
    """,
    """
    CREATE INDEX jobgraph_evidence_publish_date_utc IF NOT EXISTS
    FOR (node:Evidence) ON (node.publish_date_utc)
    """,
    """
    CREATE INDEX jobgraph_evidence_publish_date_local IF NOT EXISTS
    FOR (node:Evidence) ON (node.publish_date_local)
    """,
)

CONSTRAINT_SCHEMA = {
    "jobgraph_crawl_batch_id_unique": (
        "UNIQUENESS",
        "NODE",
        ("CrawlBatch",),
        ("id",),
    ),
    "jobgraph_evidence_id_unique": (
        "UNIQUENESS",
        "NODE",
        ("Evidence",),
        ("id",),
    ),
    "jobgraph_job_posting_id_unique": (
        "UNIQUENESS",
        "NODE",
        ("JobPosting",),
        ("id",),
    ),
    "jobgraph_job_id_unique": ("UNIQUENESS", "NODE", ("Job",), ("id",)),
    "jobgraph_company_id_unique": (
        "UNIQUENESS",
        "NODE",
        ("Company",),
        ("id",),
    ),
    "jobgraph_source_id_unique": (
        "UNIQUENESS",
        "NODE",
        ("Source",),
        ("id",),
    ),
}

INDEX_SCHEMA = {
    "jobgraph_evidence_posting_key": (
        "RANGE",
        "ONLINE",
        "NODE",
        ("Evidence",),
        ("posting_key",),
    ),
    "jobgraph_evidence_publish_date_utc": (
        "RANGE",
        "ONLINE",
        "NODE",
        ("Evidence",),
        ("publish_date_utc",),
    ),
    "jobgraph_evidence_publish_date_local": (
        "RANGE",
        "ONLINE",
        "NODE",
        ("Evidence",),
        ("publish_date_local",),
    ),
}

SHOW_CONSTRAINTS_QUERY = """
SHOW CONSTRAINTS YIELD name, type, entityType, labelsOrTypes, properties
RETURN name, type, entityType, labelsOrTypes, properties
"""

SHOW_INDEXES_QUERY = """
SHOW INDEXES YIELD name, type, state, entityType, labelsOrTypes, properties
RETURN name, type, state, entityType, labelsOrTypes, properties
"""

AWAIT_INDEXES_QUERY = "CALL db.awaitIndexes($timeout_seconds)"

CONSTRAINT_FIELDS = ("type", "entityType", "labelsOrTypes", "properties")
INDEX_FIELDS = ("type", "state", "entityType", "labelsOrTypes", "properties")
SCHEMA_TYPE_ALIASES = {
    "NODE_PROPERTY_UNIQUENESS": "UNIQUENESS",
}


UPSERT_BATCH_QUERY = """
MERGE (batch:CrawlBatch {id: $batch_id})
ON CREATE SET
  batch.input_hash = $input_hash,
  batch.observed_at = $observed_at,
  batch.crawler_version = $crawler_version,
  batch.record_count = $record_count,
  batch.evidence_count = $evidence_count,
  batch.status = 'writing'
RETURN batch.input_hash AS input_hash, batch.observed_at AS observed_at
"""


UPSERT_EVIDENCES_QUERY = """
UNWIND $rows AS row
MERGE (evidence:Evidence:JobPosting {id: row.evidence_id})
SET evidence += row.evidence_properties
SET evidence.first_seen_at =
      CASE
        WHEN evidence.first_seen_at IS NULL
          OR evidence.first_seen_at > $observed_at
        THEN $observed_at
        ELSE evidence.first_seen_at
      END,
    evidence.last_seen_at =
      CASE
        WHEN evidence.last_seen_at IS NULL
          OR evidence.last_seen_at < $observed_at
        THEN $observed_at
        ELSE evidence.last_seen_at
      END
"""


UPSERT_JOBS_QUERY = """
UNWIND $rows AS row
MATCH (evidence:Evidence {id: row.evidence_id})
MERGE (job:Job {id: row.job.id})
SET job.name = row.job.name,
    job.normalized_name = row.job.normalized_name
MERGE (job)-[proved:PROVED_BY {id: row.proved_by_id}]->(evidence)
SET proved.first_seen_at =
      CASE
        WHEN proved.first_seen_at IS NULL OR proved.first_seen_at > $observed_at
        THEN $observed_at
        ELSE proved.first_seen_at
      END,
    proved.last_seen_at =
      CASE
        WHEN proved.last_seen_at IS NULL OR proved.last_seen_at < $observed_at
        THEN $observed_at
        ELSE proved.last_seen_at
      END
"""


UPSERT_COMPANIES_QUERY = """
UNWIND $rows AS row
MATCH (evidence:Evidence {id: row.evidence_id})
MERGE (company:Company {id: row.company.id})
SET company.name = row.company.name,
    company.normalized_name = row.company.normalized_name
MERGE (company)-[posted:POSTED {id: row.posted_id}]->(evidence)
SET posted.first_seen_at =
      CASE
        WHEN posted.first_seen_at IS NULL OR posted.first_seen_at > $observed_at
        THEN $observed_at
        ELSE posted.first_seen_at
      END,
    posted.last_seen_at =
      CASE
        WHEN posted.last_seen_at IS NULL OR posted.last_seen_at < $observed_at
        THEN $observed_at
        ELSE posted.last_seen_at
      END
"""


UPSERT_SOURCES_QUERY = """
UNWIND $rows AS row
MATCH (evidence:Evidence {id: row.evidence_id})
MERGE (source:Source {id: row.source.id})
SET source.name = row.source.name,
    source.normalized_name = row.source.normalized_name
MERGE (evidence)-[relation:FROM_SOURCE {id: row.from_source_id}]->(source)
SET relation.first_seen_at =
      CASE
        WHEN relation.first_seen_at IS NULL
          OR relation.first_seen_at > $observed_at
        THEN $observed_at
        ELSE relation.first_seen_at
      END,
    relation.last_seen_at =
      CASE
        WHEN relation.last_seen_at IS NULL
          OR relation.last_seen_at < $observed_at
        THEN $observed_at
        ELSE relation.last_seen_at
      END
"""


LINK_BATCH_QUERY = """
UNWIND $rows AS row
MATCH (batch:CrawlBatch {id: $batch_id})
MATCH (evidence:Evidence {id: row.evidence_id})
MERGE (batch)-[observed:OBSERVED {id: row.observed_id}]->(evidence)
SET observed.occurrence_count = row.occurrence_count,
    observed.crawler_payloads_json = row.crawler_payloads_json
"""


COMMIT_BATCH_QUERY = """
MATCH (batch:CrawlBatch {id: $batch_id})
SET batch.status = 'committed',
    batch.committed_at = coalesce(batch.committed_at, $committed_at)
RETURN batch.id AS batch_id, batch.committed_at AS committed_at
"""


def _consume(transaction: ManagedTransaction, query: str, **parameters: Any) -> None:
    transaction.run(query, **parameters).consume()


def _observed_relation_id(batch_id: str, evidence_id: str) -> str:
    value = "\0".join((batch_id, evidence_id))
    return f"observed_{hashlib.sha256(value.encode('utf-8')).hexdigest()}"


def _schema_rows(result: Any) -> list[Any]:
    if hasattr(result, "records"):
        return list(result.records)
    if isinstance(result, tuple) and result:
        return list(result[0])
    raise RuntimeError("Neo4j did not return schema metadata")


def _validate_schema(
    records: list[Any],
    expected: dict[str, tuple[Any, ...]],
    fields: tuple[str, ...],
) -> None:
    def definition(record: Any) -> tuple[Any, ...]:
        values = []
        for field in fields:
            value = record[field]
            if field == "type":
                value = SCHEMA_TYPE_ALIASES.get(value, value)
            values.append(tuple(value) if isinstance(value, list) else value)
        return tuple(values)

    actual = {
        record["name"]: definition(record) for record in records
    }
    actual_definitions = set(actual.values())
    missing = sorted(
        name
        for name, expected_definition in expected.items()
        if expected_definition not in actual_definitions
    )
    mismatched = sorted(
        name for name in expected if name in actual and actual[name] != expected[name]
    )
    if missing or mismatched:
        details = []
        if missing:
            details.append(f"missing: {', '.join(missing)}")
        if mismatched:
            details.append(f"wrong definition: {', '.join(mismatched)}")
        message = "; ".join(details)
        raise RuntimeError(
            f"Neo4j knowledge graph schema verification failed ({message})"
        )


class Neo4jJobPostingRepository:
    """Persist one crawler batch in a single retryable write transaction."""

    def __init__(self, driver: Driver, database: str = "neo4j") -> None:
        if not database.strip():
            raise ValueError("Neo4j database must not be blank")
        self._driver = driver
        self._database = database

    def ensure_schema(self) -> None:
        """Create and verify schema; call explicitly with an admin-capable account."""

        for query in SCHEMA_QUERIES:
            self._driver.execute_query(query, database_=self._database)
        self._driver.execute_query(
            AWAIT_INDEXES_QUERY,
            timeout_seconds=300,
            database_=self._database,
        )
        constraint_result = self._driver.execute_query(
            SHOW_CONSTRAINTS_QUERY,
            database_=self._database,
        )
        index_result = self._driver.execute_query(
            SHOW_INDEXES_QUERY,
            database_=self._database,
        )
        _validate_schema(
            _schema_rows(constraint_result),
            CONSTRAINT_SCHEMA,
            CONSTRAINT_FIELDS,
        )
        _validate_schema(
            _schema_rows(index_result),
            INDEX_SCHEMA,
            INDEX_FIELDS,
        )

    def store_batch(self, batch: JobPostingGraphBatch) -> GraphWriteResult:
        requested_commit_time = datetime.now(timezone.utc)
        with self._driver.session(database=self._database) as session:
            stored_commit_time = session.execute_write(
                self._store_batch_transaction,
                batch,
                requested_commit_time,
            )
        if hasattr(stored_commit_time, "to_native"):
            committed_at = stored_commit_time.to_native()
        elif isinstance(stored_commit_time, datetime):
            committed_at = stored_commit_time
        else:
            committed_at = datetime.fromisoformat(
                str(stored_commit_time).replace("Z", "+00:00")
            )
        return GraphWriteResult(
            batch_id=batch.batch_id,
            input_hash=batch.input_hash,
            record_count=batch.record_count,
            evidence_count=batch.evidence_count,
            job_count=batch.job_count,
            company_count=batch.company_count,
            source_count=batch.source_count,
            committed_at=committed_at,
        )

    @staticmethod
    def _store_batch_transaction(
        transaction: ManagedTransaction,
        batch: JobPostingGraphBatch,
        committed_at: datetime,
    ) -> datetime | str:
        requested_observed_at = batch.observed_at
        batch_result = transaction.run(
            UPSERT_BATCH_QUERY,
            batch_id=batch.batch_id,
            input_hash=batch.input_hash,
            observed_at=requested_observed_at,
            crawler_version=batch.crawler_version,
            record_count=batch.record_count,
            evidence_count=batch.evidence_count,
        ).single()
        if batch_result is None:
            raise RuntimeError("Neo4j did not return the crawl batch")
        if batch_result["input_hash"] != batch.input_hash:
            raise BatchConflictError(
                f"batch_id {batch.batch_id!r} is already bound to different input"
            )
        observed_at = batch_result["observed_at"] or requested_observed_at

        _consume(
            transaction,
            UPSERT_EVIDENCES_QUERY,
            rows=[row.evidence_row() for row in batch.rows],
            observed_at=observed_at,
        )

        job_rows = [
            job_row for row in batch.rows if (job_row := row.job_row()) is not None
        ]
        if job_rows:
            _consume(
                transaction,
                UPSERT_JOBS_QUERY,
                rows=job_rows,
                observed_at=observed_at,
            )

        company_rows = [
            company_row
            for row in batch.rows
            if (company_row := row.company_row()) is not None
        ]
        if company_rows:
            _consume(
                transaction,
                UPSERT_COMPANIES_QUERY,
                rows=company_rows,
                observed_at=observed_at,
            )

        source_rows = [
            source_row
            for row in batch.rows
            if (source_row := row.source_row()) is not None
        ]
        if source_rows:
            _consume(
                transaction,
                UPSERT_SOURCES_QUERY,
                rows=source_rows,
                observed_at=observed_at,
            )

        observed_rows = [
            {
                "evidence_id": row.evidence_id,
                "observed_id": _observed_relation_id(
                    batch.batch_id,
                    row.evidence_id,
                ),
                "occurrence_count": row.occurrence_count,
                "crawler_payloads_json": list(row.crawler_payloads_json),
            }
            for row in batch.rows
        ]
        _consume(
            transaction,
            LINK_BATCH_QUERY,
            rows=observed_rows,
            batch_id=batch.batch_id,
        )
        commit_result = transaction.run(
            COMMIT_BATCH_QUERY,
            batch_id=batch.batch_id,
            committed_at=committed_at,
        ).single()
        if commit_result is None:
            raise RuntimeError("Neo4j did not commit the crawl batch")
        return commit_result["committed_at"]
