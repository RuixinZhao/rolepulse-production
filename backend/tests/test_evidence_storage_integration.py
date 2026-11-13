from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, text

from app.repositories.data_governance.evidence_storage import EvidenceStorageRepository
from app.services.data_governance.duplicate_detection import EvidenceDuplicateGovernance
from app.services.data_governance.freshness import EvidenceFreshnessGovernance


DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not configured")
def test_evidence_governance_relations_persist_transactionally() -> None:
    assert DATABASE_URL is not None
    task_id = "external_evidence_governance_integration"
    documents = [
        {
            "source_document_id": "srcdoc_governance_integration_a",
            "source_platform": "infoq",
            "source_name": "InfoQ",
            "source_domain": "infoq.cn",
            "source_url": "https://infoq.cn/article/governance-test?utm_source=a",
            "published_at": "2026-08-01",
            "crawled_at": "2026-08-02T00:00:00+00:00",
            "date_confidence": "high",
            "content_hash": "integration_hash_a",
            "raw_text": "A deterministic integration test article about vector search governance.",
            "compliance_status": "test",
            "metadata": {},
        },
        {
            "source_document_id": "srcdoc_governance_integration_b",
            "source_platform": "infoq",
            "source_name": "InfoQ",
            "source_domain": "infoq.cn",
            "source_url": "https://www.infoq.cn/article/governance-test?from=b",
            "published_at": "2026-08-01",
            "crawled_at": "2026-08-02T00:00:00+00:00",
            "date_confidence": "high",
            "content_hash": "integration_hash_b",
            "raw_text": "A deterministic integration test article about vector search governance.",
            "compliance_status": "test",
            "metadata": {},
        },
    ]
    evidences = [
        {
            "evidence_id": f"ev_governance_integration_{suffix}",
            "source_document_id": document["source_document_id"],
            "source_ref": document["source_url"],
            "source_name": "InfoQ",
            "observed_at": "2026-08-01",
            "excerpt": "Vector search governance integration evidence.",
            "stance": "support",
            "confidence": 0.8,
            "metadata": {"source_platform": "infoq"},
        }
        for suffix, document in zip(("a", "b"), documents, strict=True)
    ]
    duplicate_governance = EvidenceDuplicateGovernance()
    duplicate_governance.enrich_for_candidate_retrieval(documents)
    governance = duplicate_governance.govern(documents)
    freshness = EvidenceFreshnessGovernance().apply(documents, evidences)
    repository = EvidenceStorageRepository(DATABASE_URL)
    engine = create_engine(DATABASE_URL)
    try:
        result = repository.persist(
            task={
                "task_id": task_id,
                "status": "success",
                "stage": "completed",
                "progress": 100,
                "options": {},
                "result": {},
            },
            source_documents=documents,
            evidence_items=evidences,
            governance=governance,
            freshness=freshness,
        )
        with engine.connect() as connection:
            relation_count = connection.execute(
                text(
                    "SELECT count(*) FROM core.evidence_duplicate_relations "
                    "WHERE dataset_id = :dataset_id"
                ),
                {"dataset_id": result["dataset_id"]},
            ).scalar_one()
            assert relation_count == 1
            freshness_status = connection.execute(
                text(
                    "SELECT metadata #>> '{freshness,status}' FROM core.evidence_items "
                    "WHERE evidence_id = 'ev_governance_integration_a'"
                )
            ).scalar_one()
            assert freshness_status == "fresh"
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM core.datasets WHERE dataset_id = :dataset_id"),
                {"dataset_id": f"dataset_{task_id}"},
            )
        engine.dispose()
