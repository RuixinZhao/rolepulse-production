from datetime import date

from app.core.config import settings
from app.services.emerging_role_radar.candidate_catalog import (
    EmergingRoleCandidateCatalog,
)
from app.services.emerging_role_radar.knowledge_base import RoleKnowledgeBase


def _record(
    record_id: str,
    title: str,
    published_at: str | None,
    *,
    status: str = "valid",
    latest: bool = True,
) -> dict:
    return {
        "record_id": record_id,
        "normalized_title": title,
        "published_at": published_at,
        "cleaning_status": status,
        "is_latest_version": latest,
        "company_name": "示例企业",
        "source_name": "企业招聘官网",
        "source_url": f"https://example.com/{record_id}",
        "responsibilities": ["建设岗位职责闭环"],
        "requirements": ["具备岗位专业经验"],
        "skills": ["Python"],
    }


def test_duplicate_history_prevents_false_new_role_classification() -> None:
    catalog = EmergingRoleCandidateCatalog(
        [
            _record(
                "history",
                "AI产品经理",
                "2024-09-02",
                status="exact_duplicate",
                latest=False,
            ),
            _record("current", "AI产品经理", "2026-05-07"),
            _record("new", "AI数据闭环工程师", "2026-04-08"),
        ],
        cutoff=date(2026, 2, 1),
        today=date(2026, 8, 14),
    )

    assert [item.name for item in catalog.candidates] == ["AI数据闭环工程师"]
    assert catalog.historical_roles[0].name == "AI产品经理"
    assert catalog.historical_roles[0].first_observed_at == date(2024, 9, 2)
    assert catalog.historical_roles[0].evidence_ids == ["current"]


def test_future_and_missing_dates_are_quarantined() -> None:
    catalog = EmergingRoleCandidateCatalog(
        [
            _record("future", "未来岗位", "2026-12-01"),
            _record("missing", "无日期岗位", None),
        ],
        cutoff=date(2026, 2, 1),
        today=date(2026, 8, 14),
    )

    assert catalog.candidates == ()
    assert catalog.audit_summary()["quarantined_title_count"] == 2


def test_candidate_without_disclosed_company_is_quarantined() -> None:
    record = _record("anonymous", "匿名新岗位", "2026-07-01")
    record["company_name"] = None
    catalog = EmergingRoleCandidateCatalog(
        [record],
        cutoff=date(2026, 2, 1),
        today=date(2026, 8, 14),
    )

    assert catalog.candidates == ()
    assert catalog.audit_summary()["quarantined"] == [
        {
            "title": "匿名新岗位",
            "reason": "no_disclosed_company",
            "record_count": 1,
        }
    ]


def test_snapshot_classification_counts_are_reproducible() -> None:
    catalog = EmergingRoleCandidateCatalog.from_path(
        settings.governed_jds_path,
        cutoff=date(2026, 2, 1),
        today=date(2026, 8, 14),
    )

    audit = catalog.audit_summary()
    assert audit["candidate_count"] == 20
    assert audit["historical_rag_role_count"] == 13
    assert audit["quarantined_title_count"] == 55

    rag = RoleKnowledgeBase.from_catalog_roles(catalog.historical_roles)
    assert len(rag.documents) == 13
    assert all(document.profile()["responsibilities"] for document in rag.documents)
    assert all(document.profile()["capabilities"] for document in rag.documents)
