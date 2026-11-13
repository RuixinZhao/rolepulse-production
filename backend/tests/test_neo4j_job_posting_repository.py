from __future__ import annotations

from datetime import datetime, timezone
import unittest

from app.domain.job_posting_graph import BatchConflictError
from app.repositories.data_governance.neo4j_job_postings import (
    CONSTRAINT_SCHEMA,
    INDEX_SCHEMA,
    SCHEMA_QUERIES,
    Neo4jJobPostingRepository,
)
from app.services.data_governance.graph_ingestion import (
    build_job_posting_graph_batch,
)


def posting(**overrides):
    value = {
        "jd_id": "REMOTIVE-abc123",
        "title": "Senior Python Engineer",
        "company": "Example Robotics",
        "source": "Remotive",
        "city": "Remote",
        "salary": "$100k-$130k",
        "publish_date": "2026-07-20T10:00:00Z",
        "description": "Build reliable Python services.",
        "raw_text": "Build reliable Python services.",
        "url": "https://example.test/jobs/abc123",
    }
    value.update(overrides)
    return value


class FakeResult:
    def __init__(self, record=None) -> None:
        self.record = record
        self.consumed = False

    def single(self):
        return self.record

    def consume(self):
        self.consumed = True
        return None


class FakeEagerResult:
    def __init__(self, records=None) -> None:
        self.records = records or []


class FakeTransaction:
    def __init__(self, existing_hash=None) -> None:
        self.existing_hash = existing_hash
        self.calls = []

    def run(self, query, **parameters):
        self.calls.append((query, parameters))
        if "RETURN batch.input_hash AS input_hash" in query:
            return FakeResult(
                {
                    "input_hash": self.existing_hash or parameters["input_hash"],
                    "observed_at": parameters["observed_at"],
                }
            )
        if "RETURN batch.id AS batch_id" in query:
            return FakeResult(
                {
                    "batch_id": parameters["batch_id"],
                    "committed_at": parameters["committed_at"],
                }
            )
        return FakeResult()


class FakeSession:
    def __init__(self, transaction) -> None:
        self.transaction = transaction
        self.execute_write_calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def execute_write(self, callback, *args):
        self.execute_write_calls += 1
        return callback(self.transaction, *args)


class FakeDriver:
    def __init__(
        self,
        existing_hash=None,
        omit_schema_name=None,
        schema_names=None,
        schema_overrides=None,
    ) -> None:
        self.transaction = FakeTransaction(existing_hash)
        self.session_instance = FakeSession(self.transaction)
        self.schema_calls = []
        self.requested_database = None
        self.omit_schema_name = omit_schema_name
        self.schema_names = schema_names or {}
        self.schema_overrides = schema_overrides or {}

    def execute_query(self, query, **parameters):
        self.schema_calls.append((query, parameters))
        if "SHOW CONSTRAINTS" in query:
            expected = CONSTRAINT_SCHEMA
            fields = ("type", "entityType", "labelsOrTypes", "properties")
        elif "SHOW INDEXES" in query:
            expected = INDEX_SCHEMA
            fields = (
                "type",
                "state",
                "entityType",
                "labelsOrTypes",
                "properties",
            )
        else:
            return FakeEagerResult()
        records = []
        for name, definition in expected.items():
            if name == self.omit_schema_name:
                continue
            record = {
                field: list(value) if isinstance(value, tuple) else value
                for field, value in zip(fields, definition, strict=True)
            }
            record["name"] = self.schema_names.get(name, name)
            record.update(self.schema_overrides.get(name, {}))
            records.append(record)
        return FakeEagerResult(records)

    def session(self, *, database):
        self.requested_database = database
        return self.session_instance


class Neo4jJobPostingRepositoryTests(unittest.TestCase):
    def test_schema_creation_is_repeatable(self):
        driver = FakeDriver()
        repository = Neo4jJobPostingRepository(driver, "jobs")

        repository.ensure_schema()
        repository.ensure_schema()

        self.assertEqual(len(driver.schema_calls), (len(SCHEMA_QUERIES) + 3) * 2)
        self.assertTrue(
            all(
                "IF NOT EXISTS" in query
                for query, _ in driver.schema_calls
                if query in SCHEMA_QUERIES
            )
        )
        self.assertTrue(
            all(parameters["database_"] == "jobs" for _, parameters in driver.schema_calls)
        )
        self.assertTrue(
            all(
                "jobgraph_" in query
                for query, _ in driver.schema_calls
                if query in SCHEMA_QUERIES
            )
        )

    def test_schema_creation_verifies_the_actual_definition(self):
        driver = FakeDriver(omit_schema_name="jobgraph_evidence_id_unique")
        repository = Neo4jJobPostingRepository(driver)

        with self.assertRaisesRegex(RuntimeError, "jobgraph_evidence_id_unique"):
            repository.ensure_schema()

    def test_schema_verification_accepts_an_equivalent_legacy_name(self):
        driver = FakeDriver(
            schema_names={"jobgraph_job_id_unique": "constraint_legacy_job_id"}
        )
        repository = Neo4jJobPostingRepository(driver)

        repository.ensure_schema()

    def test_schema_verification_accepts_cypher_25_uniqueness_name(self):
        driver = FakeDriver(
            schema_overrides={
                "jobgraph_job_id_unique": {
                    "type": "NODE_PROPERTY_UNIQUENESS",
                }
            }
        )

        Neo4jJobPostingRepository(driver).ensure_schema()

    def test_schema_verification_rejects_wrong_type_or_offline_index(self):
        wrong_constraint = FakeDriver(
            schema_overrides={
                "jobgraph_job_id_unique": {
                    "type": "NODE_PROPERTY_EXISTENCE",
                }
            }
        )
        with self.assertRaisesRegex(RuntimeError, "jobgraph_job_id_unique"):
            Neo4jJobPostingRepository(wrong_constraint).ensure_schema()

        offline_index = FakeDriver(
            schema_overrides={
                "jobgraph_evidence_posting_key": {
                    "state": "POPULATING",
                }
            }
        )
        with self.assertRaisesRegex(RuntimeError, "jobgraph_evidence_posting_key"):
            Neo4jJobPostingRepository(offline_index).ensure_schema()

    def test_batch_is_written_by_one_managed_transaction(self):
        driver = FakeDriver()
        repository = Neo4jJobPostingRepository(driver, "jobs")
        batch = build_job_posting_graph_batch(
            [posting()],
            batch_id="crawl_20260727",
            observed_at=datetime(2026, 7, 27, tzinfo=timezone.utc),
        )

        result = repository.store_batch(batch)

        self.assertEqual(driver.requested_database, "jobs")
        self.assertEqual(driver.session_instance.execute_write_calls, 1)
        self.assertEqual(result.batch_id, "crawl_20260727")
        query_text = "\n".join(query for query, _ in driver.transaction.calls)
        self.assertIn(":Evidence:JobPosting", query_text)
        self.assertIn(":PROVED_BY", query_text)
        self.assertIn(":POSTED", query_text)
        self.assertIn(":FROM_SOURCE", query_text)
        self.assertIn(":OBSERVED", query_text)
        self.assertNotIn(":Skill", query_text)
        self.assertNotIn(":REQUIRES", query_text)

    def test_values_are_parameters_not_cypher_fragments(self):
        malicious_company = "Acme'}) MATCH (n) DETACH DELETE n //"
        driver = FakeDriver()
        repository = Neo4jJobPostingRepository(driver)
        batch = build_job_posting_graph_batch(
            [posting(company=malicious_company)],
            batch_id="crawl_malicious_value",
        )

        repository.store_batch(batch)

        query_text = "\n".join(query for query, _ in driver.transaction.calls)
        self.assertNotIn(malicious_company, query_text)
        parameters = [
            parameter
            for _, values in driver.transaction.calls
            for parameter in values.values()
        ]
        self.assertIn(malicious_company, repr(parameters))

    def test_existing_batch_with_different_input_rolls_back_as_conflict(self):
        driver = FakeDriver(existing_hash="different")
        repository = Neo4jJobPostingRepository(driver)
        batch = build_job_posting_graph_batch(
            [posting()],
            batch_id="fixed_batch",
        )

        with self.assertRaises(BatchConflictError):
            repository.store_batch(batch)

        self.assertEqual(driver.session_instance.execute_write_calls, 1)
        self.assertEqual(len(driver.transaction.calls), 1)

    def test_missing_source_skips_source_upsert(self):
        driver = FakeDriver()
        repository = Neo4jJobPostingRepository(driver)
        batch = build_job_posting_graph_batch(
            [posting(source=None)],
            batch_id="crawl_without_source",
        )

        repository.store_batch(batch)

        query_text = "\n".join(query for query, _ in driver.transaction.calls)
        self.assertNotIn("MERGE (source:Source", query_text)

    def test_empty_title_and_company_write_evidence_only(self):
        driver = FakeDriver()
        repository = Neo4jJobPostingRepository(driver)
        batch = build_job_posting_graph_batch(
            [posting(title="", company="")],
            batch_id="crawl_blank_entities",
        )

        repository.store_batch(batch)

        query_text = "\n".join(query for query, _ in driver.transaction.calls)
        self.assertIn("MERGE (evidence:Evidence:JobPosting", query_text)
        self.assertNotIn("MERGE (job:Job", query_text)
        self.assertNotIn("MERGE (company:Company", query_text)

    def test_observation_bounds_converge_for_out_of_order_batches(self):
        driver = FakeDriver()
        repository = Neo4jJobPostingRepository(driver)
        observed_at = datetime(2026, 7, 1, tzinfo=timezone.utc)
        batch = build_job_posting_graph_batch(
            [posting()],
            batch_id="crawl_backfill",
            observed_at=observed_at,
        )

        repository.store_batch(batch)

        query_text = "\n".join(query for query, _ in driver.transaction.calls)
        self.assertIn("first_seen_at > $observed_at", query_text)
        self.assertIn("last_seen_at < $observed_at", query_text)
        observed_parameters = [
            parameters["observed_at"]
            for _, parameters in driver.transaction.calls
            if "observed_at" in parameters
        ]
        self.assertTrue(observed_parameters)
        self.assertTrue(
            all(isinstance(value, datetime) for value in observed_parameters)
        )


if __name__ == "__main__":
    unittest.main()
