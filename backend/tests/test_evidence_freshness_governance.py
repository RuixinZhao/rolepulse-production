from datetime import datetime, timezone

from app.services.data_governance.freshness import EvidenceFreshnessGovernance


ANALYSIS_TIME = datetime(2026, 8, 13, tzinfo=timezone.utc)


def _document(record_id: str, **values) -> dict:
    return {
        "source_document_id": record_id,
        "source_platform": "infoq",
        "source_name": "InfoQ",
        "source_domain": "infoq.cn",
        "raw_text": "Technical Evidence",
        "metadata": {},
        **values,
    }


def _evidence(record_id: str) -> dict:
    return {
        "evidence_id": f"ev_{record_id}",
        "source_document_id": record_id,
        "confidence": 0.73,
        "metadata": {},
    }


def test_technical_evidence_freshness_is_applied_after_governance() -> None:
    documents = [
        _document("fresh", published_at="2026-07-01"),
        _document("aging", published_at="2025-10-17"),
        _document("expired", published_at="2024-01-01"),
    ]
    evidences = [_evidence(item["source_document_id"]) for item in documents]
    statuses = {"fresh": "active", "aging": "active", "expired": "duplicate"}

    result = EvidenceFreshnessGovernance().apply(
        documents,
        evidences,
        analysis_time=ANALYSIS_TIME,
    )

    assert result["status_counts"] == {"aging": 1, "expired": 1, "fresh": 1}
    assert documents[0]["metadata"]["freshness"]["weight"] == 1.0
    assert documents[2]["metadata"]["freshness"]["weight"] == 0.2
    assert evidences[2]["metadata"]["freshness"]["status"] == "expired"
    assert evidences[2]["confidence"] == 0.73
    assert statuses == {"fresh": "active", "aging": "active", "expired": "duplicate"}


def test_reference_time_fallback_missing_and_future_are_auditable() -> None:
    documents = [
        _document(
            "fallback",
            published_at="invalid",
            crawled_at="2026-08-01T00:00:00+00:00",
        ),
        _document("missing"),
        _document("future", published_at="2026-09-13"),
    ]
    evidences = [_evidence(item["source_document_id"]) for item in documents]

    result = EvidenceFreshnessGovernance().apply(
        documents,
        evidences,
        analysis_time=ANALYSIS_TIME,
    )
    by_id = {item["record_id"]: item for item in result["results"]}

    assert by_id["fallback"]["reference_time_source"] == "collected_at"
    assert "invalid_published_at" in by_id["fallback"]["warnings"]
    assert by_id["missing"]["freshness_status"] == "unknown"
    assert by_id["missing"]["freshness_weight"] == 0.5
    assert by_id["future"]["freshness_status"] == "invalid_time"
    assert by_id["future"]["freshness_weight"] == 0.0
    assert result["unknown_count"] == 1
    assert result["invalid_time_count"] == 1


def test_same_analysis_time_is_used_for_the_whole_batch() -> None:
    documents = [
        _document("one", published_at="2026-05-15"),
        _document("two", published_at="2026-05-15"),
    ]
    result = EvidenceFreshnessGovernance().apply(
        documents,
        [_evidence("one"), _evidence("two")],
        analysis_time=ANALYSIS_TIME,
    )

    assert {item["age_days"] for item in result["results"]} == {90}
    assert {item["freshness_calculated_at"] for item in result["results"]} == {
        ANALYSIS_TIME.isoformat()
    }
    assert all("30d" not in item["matched_windows"] for item in result["results"])
    assert all("90d" in item["matched_windows"] for item in result["results"])
