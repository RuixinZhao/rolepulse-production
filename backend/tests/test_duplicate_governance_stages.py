from app.services.data_governance.duplicate_detection import DuplicateDetector
from app.services.data_governance.duplicate_detection import GlobalDuplicateGovernancePlanner
from app.services.data_governance.duplicate_detection import IncrementalDuplicateMatcher
from app.services.data_governance.duplicate_detection.source_independence import (
    SourceIndependenceAnalyzer,
)


def _new_id(prefix: str) -> str:
    _new_id.counter += 1
    return f"{prefix}_{_new_id.counter}"


_new_id.counter = 0


def _record(record_id: str, source_url: str, text: str) -> dict:
    return {
        "id": record_id,
        "record_id": record_id,
        "dataset_id": "dataset_current",
        "source_name": "腾讯",
        "source_domain": "careers.tencent.com",
        "source_url": source_url,
        "company_name": "腾讯",
        "normalized_company_name": "腾讯",
        "company_group": "腾讯",
        "job_title": "AI产品经理",
        "normalized_title": "AI产品经理",
        "city": "深圳",
        "normalized_city": "深圳",
        "responsibilities": ["负责 AI 产品规划", "推动大模型能力落地"],
        "requirements": ["熟悉 LLM", "熟悉产品增长"],
        "skills": ["LLM", "产品规划"],
        "raw_text": text,
        "normalized_text": text.lower(),
        "normalized_hash": "hash_" + record_id,
        "content_hash": "content_" + record_id,
        "template_score": 0,
        "cleaning_status": "valid",
    }


def test_incremental_duplicate_uses_database_candidate() -> None:
    detector = DuplicateDetector(new_id=_new_id)
    matcher = IncrementalDuplicateMatcher(detector)
    existing = _record(
        "doc_existing",
        "https://careers.tencent.com/jobdesc.html?postId=123",
        "负责 AI 产品规划，推动大模型能力落地。熟悉 LLM 和产品增长。",
    )
    existing["dataset_id"] = "dataset_old"
    new = _record(
        "doc_new",
        "https://careers.tencent.com/jobdesc.html?postId=123&utm_source=test",
        "负责 AI 产品规划，推动大模型能力落地。熟悉 LLM 和产品增长。",
    )

    groups = matcher.detect(
        "dataset_current",
        [new],
        [existing],
        {"doc_new": new},
    )

    assert len(groups) == 1
    assert groups[0]["detection_stage"] == "database_incremental"
    assert groups[0]["primary_record_id"] == "doc_existing"
    assert new["cleaning_status"] == "exact_duplicate"
    assert new["discard_reason"] == "db_duplicate_of:doc_existing"
    assert "core.normalized_jds" in matcher.storage_candidate_sql()


def test_global_governance_plan_matches_storage_tables() -> None:
    plan = GlobalDuplicateGovernancePlanner().build_plan(
        records=[{"cleaning_status": "valid"}, {"cleaning_status": "near_duplicate"}],
        duplicate_groups=[
            {"detection_stage": "batch"},
            {"detection_stage": "database_incremental"},
        ],
    )

    assert plan["stage"] == "4.1.3C_global_duplicate_governance"
    assert "core.normalized_jds" in plan["target_tables"]
    assert "core.duplicate_clusters" in plan["target_tables"]
    assert "core.duplicate_cluster_members" in plan["target_tables"]
    assert plan["preview_stats"]["detection_stage_counts"]["database_incremental"] == 1
    assert "source_cluster_key" in plan["sql_templates"]["candidate_pairs"]


def test_source_direction_handles_mixed_timezone_datetimes() -> None:
    analyzer = SourceIndependenceAnalyzer()

    direction = analyzer.probable_direction(
        {"published_at": "2026-08-11T18:52:39+00:00"},
        {"published_at": "2026-08-11T18:53:39"},
    )

    assert direction == "left_to_right"
