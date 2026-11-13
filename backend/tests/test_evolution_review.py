import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.domain.auth.models import AuthUser
from app.services.auth import AuthError
from app.services.role_evolution.evolution_review import EvolutionReviewService


def test_candidate_is_deduplicated_and_review_keeps_original_evidence(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'review.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        admin = AuthUser(id="admin", display_name="审核人", role="ROLE_ADMIN", password_hash="x")
        hr = AuthUser(id="hr", display_name="企业", role="ROLE_HR", password_hash="x")
        session.add_all([admin, hr])
        session.commit()
        change = {"skill_id": "s1", "skill": "Python", "confidence": 0.7,
                  "evidence_ids": ["ev1"], "evidence_record_ids": {"ev1": "jd1"}}
        summary = {"algorithm_version": "v1", "changes": [change],
                   "previous": {"start": "2026-01-01", "end": "2026-03-31", "skills": {}},
                   "current": {"start": "2026-04-01", "end": "2026-06-30", "skills": {}}}
        routing = [{"skill_id": "s1", "eligible_for_automation": False, "reasons": ["证据不足"]}]
        service = EvolutionReviewService(session)
        args = dict(role_id="role1", role_name="岗位", run_id="run1", summary=summary,
                    routing=routing, evidences=[{"id": "ev1", "excerpt": "原始证据"}])
        first = service.record(**args)[0]
        second = service.record(**{**args, "run_id": "run2", "evidences": []})[0]
        assert first.id == second.id
        assert len(service.list()) == 1
        assert second.snapshot["evidences"][0]["excerpt"] == "原始证据"
        with pytest.raises(AuthError): service.decide(first.id, "rejected", "原因", hr)
        with pytest.raises(AuthError): service.decide(first.id, "rejected", "", admin)
        result = service.decide(first.id, "accepted_for_governance", "已核验", admin)
        assert result.status == "accepted_for_governance"
        assert result.review_note == "已核验"
        with pytest.raises(AuthError): service.decide(first.id, "rejected", "重复", admin)
    engine.dispose()
