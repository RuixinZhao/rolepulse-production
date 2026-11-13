from __future__ import annotations

from datetime import datetime, timezone
import os
import unittest
from uuid import uuid4

from app.core.config import settings
from app.db.neo4j import create_neo4j_driver
from app.domain.job_posting_graph import BatchConflictError
from app.repositories.data_governance.neo4j_job_postings import (
    Neo4jJobPostingRepository,
)
from app.services.data_governance.graph_ingestion import (
    build_job_posting_graph_batch,
)


RUN_INTEGRATION = os.getenv("JOBGRAPH_NEO4J_INTEGRATION") == "1"


@unittest.skipUnless(
    RUN_INTEGRATION,
    "set JOBGRAPH_NEO4J_INTEGRATION=1 to run against a disposable Neo4j database",
)
class Neo4jIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.driver = create_neo4j_driver(settings)
        cls.repository = Neo4jJobPostingRepository(
            cls.driver,
            settings.neo4j_database,
        )
        cls.repository.ensure_schema()
        cls.token = f"jobgraph_integration_{uuid4().hex}"
        cls.batch_ids = [f"{cls.token}_first", f"{cls.token}_second"]
        cls.record = {
            "jd_id": cls.token,
            "title": f"Integration Engineer {cls.token}",
            "company": f"Integration Company {cls.token}",
            "source": f"Integration Source {cls.token}",
            "city": "Test City",
            "salary": "test-only",
            "publish_date": "2026-07-20T10:00:00Z",
            "description": "Disposable Neo4j integration record.",
            "raw_text": None,
            "url": f"https://example.test/{cls.token}",
        }
        cls.first_batch = build_job_posting_graph_batch(
            [cls.record],
            batch_id=cls.batch_ids[0],
            observed_at=datetime(2026, 7, 27, tzinfo=timezone.utc),
        )
        cls.second_batch = build_job_posting_graph_batch(
            [cls.record],
            batch_id=cls.batch_ids[1],
            observed_at=datetime(2026, 7, 28, tzinfo=timezone.utc),
        )

    @classmethod
    def tearDownClass(cls) -> None:
        if not hasattr(cls, "driver"):
            return
        if hasattr(cls, "first_batch"):
            row = cls.first_batch.rows[0]
            cls.driver.execute_query(
                """
                MATCH (node)
                WHERE (node:CrawlBatch AND node.id IN $batch_ids)
                   OR (node:Evidence AND node.id IN $evidence_ids)
                   OR (node:Job AND node.id IN $job_ids)
                   OR (node:Company AND node.id IN $company_ids)
                   OR (node:Source AND node.id IN $source_ids)
                DETACH DELETE node
                """,
                batch_ids=cls.batch_ids,
                evidence_ids=[row.evidence_id],
                job_ids=[row.job_id],
                company_ids=[row.company_id],
                source_ids=[row.source_id],
                database_=settings.neo4j_database,
            )
        cls.driver.close()

    def test_idempotency_new_observation_and_conflict_rollback(self):
        self.repository.store_batch(self.first_batch)
        self.repository.store_batch(self.first_batch)
        self.repository.store_batch(self.second_batch)

        result = self.driver.execute_query(
            """
            MATCH (batch:CrawlBatch)
            WHERE batch.id IN $batch_ids
            MATCH (batch)-[observed:OBSERVED]->(evidence:Evidence)
            RETURN count(DISTINCT batch) AS batches,
                   count(DISTINCT observed) AS observations,
                   count(DISTINCT evidence) AS evidences,
                   min(evidence.first_seen_at) AS first_seen_at,
                   max(evidence.last_seen_at) AS last_seen_at
            """,
            batch_ids=self.batch_ids,
            database_=settings.neo4j_database,
        ).records[0]
        self.assertEqual(result["batches"], 2)
        self.assertEqual(result["observations"], 2)
        self.assertEqual(result["evidences"], 1)
        self.assertLess(result["first_seen_at"], result["last_seen_at"])

        conflicting = build_job_posting_graph_batch(
            [{**self.record, "description": "Conflicting payload."}],
            batch_id=self.batch_ids[0],
            observed_at=datetime(2026, 7, 27, tzinfo=timezone.utc),
        )
        with self.assertRaises(BatchConflictError):
            self.repository.store_batch(conflicting)
