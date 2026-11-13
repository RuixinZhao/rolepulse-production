from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.domain.talent_profile.profile import SkillCatalog
from app.domain.talent_profile.skill_governance import (
    SkillCandidate,
    SkillObservation,
    SkillSyncBatch,
)
from app.services.data_governance.skill_catalog_sync import SkillCatalogSyncService


def _session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    SkillCatalog.__table__.create(engine)
    SkillSyncBatch.__table__.create(engine)
    SkillCandidate.__table__.create(engine)
    SkillObservation.__table__.create(engine)
    return Session(engine)


def test_sync_matches_catalog_alias_and_stages_new_skill() -> None:
    with _session() as session:
        session.add(
            SkillCatalog(
                id="skill_kubernetes",
                name="Kubernetes",
                aliases=["K8s"],
                category="tool",
            )
        )
        session.commit()
        records = [
            {
                "id": "jd_001",
                "skills": ["k8s", "LangGraph"],
                "company": "企业甲",
                "source": "official",
                "normalized_text": "需要 K8s 与 LangGraph 项目经验",
                "confidence": 0.9,
            }
        ]

        result = SkillCatalogSyncService(session).sync_records(
            source_task_id="task_001", records=records
        )

        assert result["matched_count"] == 1
        assert result["candidate_count"] == 1
        assert result["published_count"] == 1
        candidates = list(session.scalars(select(SkillCandidate)).all())
        assert {item.status for item in candidates} == {"auto_matched", "auto_published"}
        assert len(list(session.scalars(select(SkillCatalog)).all())) == 2
        assert len(list(session.scalars(select(SkillObservation)).all())) == 2


def test_sync_is_idempotent_for_same_task() -> None:
    with _session() as session:
        records = [{"id": "jd_001", "skills": ["Python"], "confidence": 0.9}]
        service = SkillCatalogSyncService(session)
        first = service.sync_records(source_task_id="task_002", records=records)
        second = service.sync_records(source_task_id="task_002", records=records)

        assert first["idempotent"] is False
        assert second["idempotent"] is True
        assert len(list(session.scalars(select(SkillObservation)).all())) == 1


def test_dry_run_does_not_write() -> None:
    with _session() as session:
        result = SkillCatalogSyncService(session).sync_records(
            source_task_id="task_dry",
            records=[{"id": "jd_001", "skills": ["Python"]}],
            dry_run=True,
        )

        assert result["status"] == "dry_run"
        assert list(session.scalars(select(SkillCandidate)).all()) == []


def test_pending_candidates_can_be_promoted_after_policy_change() -> None:
    with _session() as session:
        candidate = SkillCandidate(
            id="skill_candidate_langgraph",
            normalized_key="langgraph",
            proposed_name="LangGraph",
            aliases=["Lang Graph"],
            proposed_category="framework",
            status="pending",
        )
        session.add(candidate)
        session.commit()

        result = SkillCatalogSyncService(session).publish_pending_candidates()

        assert result == {"promoted_count": 1, "matched_count": 0}
        assert session.get(SkillCandidate, candidate.id).status == "auto_published"
        assert session.scalar(select(SkillCatalog).where(SkillCatalog.name == "LangGraph"))
