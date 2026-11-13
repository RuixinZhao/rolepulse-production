from datetime import datetime, timezone

from app.services.data_governance.freshness import FreshnessProcessor
from app.services.data_governance.freshness.calculator import FreshnessCalculator


ANALYSIS_TIME = datetime(2026, 8, 11, tzinfo=timezone.utc)


def _record(**overrides):
    record = {
        "source_type": "jd",
        "published_at": "2026-08-01",
        "source_name": "企业官网",
        "source_domain": "example.com",
        "company_name": "示例科技",
        "job_title": "后端工程师",
        "raw_text": "负责后端系统开发",
        "responsibilities": ["负责后端系统开发"],
        "requirements": ["熟悉 Python"],
        "skills": ["Python"],
        "cleaning_status": "valid",
        "source_independence_weight": 1,
    }
    record.update(overrides)
    return record


def test_jd_freshness_bucket_rules() -> None:
    processor = FreshnessProcessor()
    cases = [
        ("2026-08-01", 1.00, "fresh"),
        ("2026-06-12", 0.85, "fresh"),
        ("2026-03-14", 0.65, "aging"),
        ("2025-12-04", 0.40, "stale"),
        ("2025-03-29", 0.15, "expired"),
    ]

    for published_at, expected_weight, expected_status in cases:
        record = _record(published_at=published_at)
        processor.apply_freshness_rules(record, analysis_time=ANALYSIS_TIME)

        assert record["freshness_weight"] == expected_weight
        assert record["freshness_status"] == expected_status
        assert record["source_category"] == "jd"
        assert record["cleaning_status"] == "valid"


def test_technical_evidence_uses_longer_buckets() -> None:
    processor = FreshnessProcessor()
    cases = [
        ("2026-06-12", 1.00, "fresh"),
        ("2026-03-14", 0.85, "fresh"),
        ("2025-10-15", 0.65, "aging"),
        ("2025-03-29", 0.40, "stale"),
        ("2024-02-23", 0.20, "expired"),
    ]

    for published_at, expected_weight, expected_status in cases:
        record = _record(source_type="technical_evidence", published_at=published_at)
        processor.apply_freshness_rules(record, analysis_time=ANALYSIS_TIME)

        assert record["freshness_weight"] == expected_weight
        assert record["freshness_status"] == expected_status
        assert record["source_category"] == "technical_evidence"


def test_standard_policy_status_overrides_old_publication_date() -> None:
    processor = FreshnessProcessor()
    active = _record(
        knowledge_type="internal_policy",
        source_type="policy",
        published_at="2022-01-01",
        document_status="active",
    )
    superseded = _record(
        knowledge_type="authoritative_standard",
        source_type="standard",
        published_at="2022-01-01",
        document_status="superseded",
    )
    draft = _record(
        knowledge_type="internal_policy",
        source_type="policy",
        published_at="2026-08-01",
        document_status="draft",
    )

    processor.apply_freshness_rules(active, analysis_time=ANALYSIS_TIME)
    processor.apply_freshness_rules(superseded, analysis_time=ANALYSIS_TIME)
    processor.apply_freshness_rules(draft, analysis_time=ANALYSIS_TIME)

    assert active["freshness_weight"] == 1.0
    assert active["freshness_status"] == "active"
    assert superseded["freshness_weight"] == 0.30
    assert superseded["freshness_status"] == "superseded"
    assert draft["freshness_weight"] == 0.30
    assert draft["freshness_status"] == "draft"


def test_time_fallback_and_missing_time_warning() -> None:
    processor = FreshnessProcessor()
    fallback = _record(published_at="not-a-date", observed_at="2026-07-01")
    missing = _record(published_at="", observed_at="", collected_at="", created_at="")

    processor.apply_freshness_rules(fallback, analysis_time=ANALYSIS_TIME)
    processor.apply_freshness_rules(missing, analysis_time=ANALYSIS_TIME)

    assert fallback["reference_time_source"] == "observed_at"
    assert "invalid_published_at" in fallback["freshness_warnings"]
    assert missing["reference_time"] is None
    assert missing["reference_time_source"] == "missing"
    assert missing["freshness_weight"] == 0.50
    assert missing["freshness_status"] == "unknown"
    assert "missing_reference_time" in missing["freshness_warnings"]


def test_future_time_tolerance_and_invalid_future() -> None:
    processor = FreshnessProcessor()
    tolerated = _record(published_at="2026-08-12")
    invalid = _record(published_at="2026-09-10")

    processor.apply_freshness_rules(tolerated, analysis_time=ANALYSIS_TIME)
    processor.apply_freshness_rules(invalid, analysis_time=ANALYSIS_TIME)

    assert tolerated["age_days"] == 0
    assert tolerated["freshness_status"] == "fresh"
    assert invalid["age_days"] == -30
    assert invalid["freshness_weight"] == 0.0
    assert invalid["freshness_status"] == "invalid_time"
    assert "reference_time_in_future" in invalid["freshness_warnings"]


def test_time_windows_and_custom_range() -> None:
    calculator = FreshnessCalculator()
    assert calculator.matched_windows(20) == ["30d", "90d", "180d", "365d"]
    assert calculator.matched_windows(100) == ["180d", "365d"]

    reference_time = datetime(2026, 7, 1, tzinfo=timezone.utc)
    assert calculator.in_custom_range(
        reference_time,
        datetime(2026, 6, 1, tzinfo=timezone.utc),
        datetime(2026, 8, 1, tzinfo=timezone.utc),
    )
    assert not calculator.in_custom_range(
        reference_time,
        datetime(2026, 7, 2, tzinfo=timezone.utc),
        datetime(2026, 8, 1, tzinfo=timezone.utc),
    )


def test_duplicate_status_is_not_rewritten_by_freshness() -> None:
    processor = FreshnessProcessor()
    record = _record(
        cleaning_status="near_duplicate",
        duplicate_group_id="dup_001",
        discard_reason="cross_source_repost_of:jd_001",
        published_at="2025-03-29",
    )

    processor.apply_freshness_rules(record, analysis_time=ANALYSIS_TIME)

    assert record["freshness_status"] == "expired"
    assert record["cleaning_status"] == "near_duplicate"
    assert record["duplicate_group_id"] == "dup_001"
    assert record["discard_reason"] == "cross_source_repost_of:jd_001"
