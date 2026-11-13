from types import SimpleNamespace
from pathlib import Path

import app.services.data_governance.service as governance_service_module
from app.services.data_governance.duplicate_detection import (
    CONTENT_REUSE,
    CROSS_SOURCE_REPOST,
    DERIVED_SOURCE,
    EXACT_DUPLICATE,
    TEMPLATE_REUSE,
    DuplicateDetector,
    EvidenceDuplicateDetector,
)
from app.services.data_governance.service import DataGovernanceService


def _new_id(prefix: str) -> str:
    _new_id.counter += 1
    return f"{prefix}_{_new_id.counter}"


_new_id.counter = 0


def _jd(
    record_id: str,
    *,
    company: str = "Acme",
    title: str = "AI Platform Engineer",
    city: str = "Shanghai",
    domain: str = "jobs.example.com",
    url: str = "https://jobs.example.com/job/123",
    responsibilities: list[str] | None = None,
    requirements: list[str] | None = None,
    skills: list[str] | None = None,
    template_score: float = 0.0,
) -> dict:
    responsibilities = responsibilities or [
        "Build industrial vision platform services for anomaly detection",
        "Optimize model inference performance and deployment quality",
    ]
    requirements = requirements or [
        "Experience with Python and machine learning systems",
        "Familiar with data quality and model evaluation",
    ]
    skills = skills or ["Python", "ML", "Data Quality"]
    text = ". ".join([title, company, *responsibilities, *requirements, *skills])
    return {
        "id": record_id,
        "record_id": record_id,
        "dataset_id": "dataset_current",
        "source_name": domain,
        "source_domain": domain,
        "source_url": url,
        "company_name": company,
        "normalized_company_name": company,
        "company_group": company,
        "job_title": title,
        "normalized_title": title,
        "city": city,
        "normalized_city": city,
        "responsibilities": responsibilities,
        "requirements": requirements,
        "skills": skills,
        "raw_text": text,
        "normalized_text": text.lower(),
        "normalized_hash": "",
        "content_hash": "",
        "template_score": template_score,
        "cleaning_status": "valid",
        "discard_reason": None,
    }


def test_jd_same_url_tracking_params_are_exact_duplicate() -> None:
    detector = DuplicateDetector(new_id=_new_id)
    left = _jd("a", url="https://jobs.example.com/job/123?utm_source=x")
    right = _jd("b", url="https://jobs.example.com/job/123?from=y")

    groups = detector.detect("dataset", [left, right], {"a": left, "b": right})

    assert groups[0]["relation_type"] == EXACT_DUPLICATE
    assert {left["cleaning_status"], right["cleaning_status"]} == {"valid", "exact_duplicate"}


def test_different_company_high_text_overlap_is_content_reuse_not_discarded() -> None:
    detector = DuplicateDetector(new_id=_new_id)
    shared = [
        "Build industrial vision platform services for anomaly detection",
        "Optimize model inference performance and deployment quality",
    ]
    left = _jd("a", company="CompanyA", url="https://jobs.example.com/job/111", responsibilities=shared)
    right = _jd(
        "b",
        company="CompanyB",
        url="https://jobs.example.org/job/222",
        responsibilities=[
            "Maintain corporate web sites and content operations",
            "Build industrial vision platform services for anomaly detection",
            "Optimize model inference performance and deployment quality",
        ],
    )

    groups = detector.detect("dataset", [left, right], {"a": left, "b": right})

    assert any(group["relation_type"] == CONTENT_REUSE for group in groups)
    assert right["cleaning_status"] == "valid"
    assert right["discard_reason"] is None


def test_template_signature_only_is_template_reuse_not_near_duplicate() -> None:
    detector = DuplicateDetector(new_id=_new_id)
    left = _jd(
        "a",
        company="CompanyA",
        url="https://jobs.example.com/job/111",
        responsibilities=["Coordinate daily operations and stakeholder communication"],
        requirements=["Bachelor degree and good communication capability"],
        template_score=0.8,
    )
    right = _jd(
        "b",
        company="CompanyB",
        url="https://jobs.example.org/job/222",
        responsibilities=["Operate customer service workflow and weekly reporting"],
        requirements=["Bachelor degree and good communication capability"],
        template_score=0.8,
    )

    groups = detector.detect("dataset", [left, right], {"a": left, "b": right})

    assert any(group["relation_type"] == TEMPLATE_REUSE for group in groups)
    assert right["cleaning_status"] == "valid"


def test_cross_source_repost_keeps_external_status_compatible() -> None:
    detector = DuplicateDetector(new_id=_new_id)
    left = _jd("a", domain="source-a.example.com")
    right = _jd(
        "b",
        domain="source-b.example.com",
        url="https://source-b.example.com/job/456",
        requirements=[
            "Experience with Python and machine learning systems",
            "Familiar with data quality and model evaluation in production",
        ],
    )

    groups = detector.detect("dataset", [left, right], {"a": left, "b": right})

    assert any(group["relation_type"] == CROSS_SOURCE_REPOST for group in groups)
    assert {left["cleaning_status"], right["cleaning_status"]} == {"valid", "near_duplicate"}
    discarded = right if right["cleaning_status"] == "near_duplicate" else left
    assert discarded["discard_reason"].startswith("cross_source_repost_of:")


def test_evidence_article_stackoverflow_and_github_policies() -> None:
    detector = EvidenceDuplicateDetector(new_id=_new_id)
    article_relations = detector.detect(
        [
            {"id": "ev1", "source_url": "https://www.infoq.cn/article/abc?utm_source=x", "content": "A long technical article about AI systems."},
            {"id": "ev2", "source_url": "https://infoq.cn/article/abc?from=y", "content": "A long technical article about AI systems."},
        ]
    )
    assert article_relations[0]["relation_type"] == EXACT_DUPLICATE

    so_relations = detector.detect(
        [
            {"id": "so1", "source_url": "https://stackoverflow.com/questions/123/foo", "content": "How to tune vector search in Python?"},
            {"id": "so2", "source_url": "https://stackoverflow.com/questions/123/bar", "content": "How to tune vector search in Python?"},
        ]
    )
    assert so_relations[0]["relation_type"] == EXACT_DUPLICATE

    github_relations = detector.detect(
        [
            {"id": "gh1", "source_url": "https://github.com/owner/original", "content": "repo"},
            {
                "id": "gh2",
                "source_url": "https://github.com/user/fork",
                "content": "repo",
                "metadata": {"fork": True, "parent": "owner/original"},
            },
        ]
    )
    assert github_relations[0]["relation_type"] == DERIVED_SOURCE


def test_incremental_candidates_auto_query_repository(monkeypatch) -> None:
    service = DataGovernanceService()
    record = _jd("new")
    returned = _jd("old")
    returned["record_id"] = "old"

    class FakeEngine:
        def dispose(self) -> None:
            pass

    class FakeSession:
        def __init__(self, engine) -> None:
            self.engine = engine

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            pass

    class FakeRepository:
        def __init__(self, session) -> None:
            self.session = session

        def list_candidates(self, item):
            return [returned]

    monkeypatch.setattr(
        governance_service_module,
        "settings",
        SimpleNamespace(
            governance_storage_enabled=True,
            governance_storage_database_url="postgresql://example",
        ),
    )
    monkeypatch.setattr(governance_service_module, "create_engine", lambda *args, **kwargs: FakeEngine())
    monkeypatch.setattr(governance_service_module, "Session", FakeSession)
    monkeypatch.setattr(
        governance_service_module,
        "NormalizedJdDuplicateCandidateRepository",
        FakeRepository,
    )

    candidates = service._incremental_candidate_records("dataset_new", [record], {})

    assert [candidate["record_id"] for candidate in candidates] == ["old"]


def test_incremental_candidates_db_failure_falls_back_to_memory(monkeypatch) -> None:
    service = DataGovernanceService()
    old = _jd("old")
    old["dataset_id"] = "dataset_old"
    service.records[old["id"]] = old
    options = {}

    monkeypatch.setattr(
        governance_service_module,
        "settings",
        SimpleNamespace(
            governance_storage_enabled=True,
            governance_storage_database_url="postgresql://example",
        ),
    )

    def raise_error(*args, **kwargs):
        raise RuntimeError("db unavailable")

    monkeypatch.setattr(governance_service_module, "create_engine", raise_error)

    candidates = service._incremental_candidate_records("dataset_new", [_jd("new")], options)

    assert candidates == [old]
    assert "database candidate recall failed" in options["_duplicate_candidate_warning"]


def test_final_evidence_source_type_contract_is_unchanged() -> None:
    schema_path = Path(__file__).resolve().parents[1] / "app" / "schemas" / "data_governance" / "knowledge_graph.py"
    schema_text = schema_path.read_text(encoding="utf-8")
    assert 'EvidenceSourceType = Literal["jd", "report", "interview", "other"]' in schema_text
