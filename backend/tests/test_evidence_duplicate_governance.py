from app.services.data_governance.duplicate_detection import (
    DERIVED_SOURCE,
    EXACT_DUPLICATE,
    EvidenceDuplicateGovernance,
)


def _document(
    record_id: str,
    url: str,
    text: str,
    *,
    metadata: dict | None = None,
) -> dict:
    return {
        "source_document_id": record_id,
        "source_name": "Technical source",
        "source_domain": url.split("/", 3)[2],
        "source_url": url,
        "published_at": "2026-08-01",
        "crawled_at": "2026-08-02T00:00:00+00:00",
        "raw_text": text,
        "metadata": metadata or {},
    }


def test_batch_governance_marks_only_non_primary_exact_record_duplicate() -> None:
    governance = EvidenceDuplicateGovernance()
    records = [
        _document(
            "srcdoc_a",
            "https://www.infoq.cn/article/vector-search?utm_source=test",
            "Vector search uses an approximate nearest neighbor index.",
        ),
        _document(
            "srcdoc_b",
            "https://infoq.cn/article/vector-search?from=feed",
            "Vector search uses an approximate nearest neighbor index.",
        ),
    ]

    result = governance.govern(records)

    assert result["relation_count"] == 1
    assert result["relations"][0]["relation_type"] == EXACT_DUPLICATE
    assert result["duplicate_record_count"] == 1
    assert sorted(result["document_statuses"].values()) == ["active", "duplicate"]
    assert result["independence_cluster_count"] == 1


def test_database_candidate_remains_primary_for_discarding_relation() -> None:
    governance = EvidenceDuplicateGovernance()
    current = _document(
        "srcdoc_new",
        "https://stackoverflow.com/questions/123/vector-search-copy",
        "How should a vector search index be tuned?",
    )
    historical = _document(
        "srcdoc_old",
        "https://stackoverflow.com/questions/123/vector-search",
        "How should a vector search index be tuned?",
    )
    historical["evidence_cluster_id"] = "evcluster_existing"

    result = governance.govern([current], [historical])

    relation = result["relations"][0]
    assert relation["detector_stage"] == "evidence_database_incremental"
    assert relation["record_id"] == "srcdoc_new"
    assert relation["primary_record_id"] == "srcdoc_old"
    assert relation["independence_cluster_id"] == "evcluster_existing"
    assert result["document_statuses"] == {"srcdoc_new": "duplicate"}


def test_github_fork_is_clustered_but_not_discarded() -> None:
    governance = EvidenceDuplicateGovernance()
    records = [
        _document("srcdoc_original", "https://github.com/owner/original", "repository"),
        _document(
            "srcdoc_fork",
            "https://github.com/user/fork",
            "repository",
            metadata={"fork": True, "parent": "owner/original"},
        ),
    ]

    result = governance.govern(records)

    assert result["relations"][0]["relation_type"] == DERIVED_SOURCE
    assert result["duplicate_record_count"] == 0
    assert set(result["document_statuses"].values()) == {"active"}
    assert result["independence_cluster_count"] == 1


def test_candidate_enrichment_keeps_raw_document_and_adds_internal_keys() -> None:
    governance = EvidenceDuplicateGovernance()
    document = _document(
        "srcdoc_one",
        "https://www.infoq.cn/article/a?utm_source=test",
        "Original technical evidence text.",
    )

    governance.enrich_for_candidate_retrieval([document])

    assert document["raw_text"] == "Original technical evidence text."
    assert document["normalized_source_url"] == "infoq.cn/article/a"
    assert document["normalized_hash"]
    assert document["content_hash"]
