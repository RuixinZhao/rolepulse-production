import json
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.domain.matching_diagnosis.models import JobVersion
from app.domain.role_evolution.models import EvolutionReviewCandidate
from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.services.role_evolution import evolution_auto_apply as auto
from app.services.role_evolution.evolution_review import EvolutionReviewService


def setup(tmp_path, monkeypatch, *, low=False, no_raw=False):
    engine = create_engine(f"sqlite:///{(tmp_path / 'catalog.db').as_posix()}")
    Base.metadata.create_all(engine)
    repository = FileKnowledgeGraphRepository(tmp_path / "graphs")
    original = JobKnowledgeGraph.model_validate(json.loads(
        (Path(__file__).resolve().parents[1] / "examples/backend_engineer_v1.json").read_text(encoding="utf-8")))
    repository.save(original)
    monkeypatch.setattr(auto, "settings", SimpleNamespace(knowledge_graph_index_path=tmp_path / "index.db"))
    session = Session(engine, expire_on_commit=False)
    evidence_ids = [f"ev_{i}" for i in range(5)]
    change = {"skill_id": "market_python", "skill": "Python", "confidence": 0.95,
              "change_kind": "enhance", "change_label": "重要性增强",
              "weight_before": .2, "weight_after": .7, "evidence_ids": evidence_ids,
              "evidence_record_ids": {ev: f"jd_{i}" for i, ev in enumerate(evidence_ids)}, "company_count": 5}
    evidence = [{"id": ev, "source": f"source_{i % 2}", "company": f"company_{i}",
                 "date": "2026-05-01", "confidence": .9, "excerpt": "招聘要求 Python",
                 "raw_text": "" if no_raw else "要求具备 Python 开发经验"}
                for i, ev in enumerate(evidence_ids)]
    if no_raw:
        for item in evidence: item["excerpt"] = "不含该技能的证据"
    summary = {"algorithm_version": "test-v1", "changes": [change],
               "previous": {"start": "2026-01-01", "end": "2026-03-31", "skills": {}},
               "current": {"start": "2026-04-01", "end": "2026-06-30", "skills": {}}}
    routing = [{"skill_id": "market_python", "eligible_for_automation": not low, "reasons": ["置信度不足"] if low else []}]
    candidate = EvolutionReviewService(session).record(
        role_id=original.role.id, role_name=original.role.name, run_id="r1",
        summary=summary, routing=routing, evidences=evidence)[0]
    return session, engine, repository, original, candidate.id


def test_auto_publish_is_evidenced_versioned_and_idempotent(tmp_path, monkeypatch):
    session, engine, repo, original, candidate_id = setup(tmp_path, monkeypatch)
    success, graph_id = auto.apply_candidate(session, candidate_id, repository=repo)
    assert success, graph_id
    result = repo.get(graph_id)
    assert result.version_meta.status == "published"
    assert result.version_meta.based_on == original.graph_id
    assert result.requirements == original.requirements
    assert len(result.market_observations) == 1
    observation = result.market_observations[0]
    assert observation.skill_id == "skill_python"
    assert observation.score_after == .7
    assert len(observation.evidence_ids) == 5
    assert all("Python" in e.excerpt for e in result.evidences if e.id in observation.evidence_ids)
    assert session.get(JobVersion, graph_id) is not None
    assert session.get(EvolutionReviewCandidate, candidate_id).status == "auto_applied"
    assert auto.apply_candidate(session, candidate_id, repository=repo) == (True, graph_id)
    assert len(repo.versions_for_role(original.role.id)) == 2
    session.close(); engine.dispose()


def test_missing_evidence_or_low_confidence_never_changes_graph(tmp_path, monkeypatch):
    session, engine, repo, original, candidate_id = setup(tmp_path, monkeypatch, no_raw=True)
    success, reason = auto.apply_candidate(session, candidate_id, repository=repo)
    assert not success and "证据" in reason
    assert repo.latest()[0].graph_id == original.graph_id
    assert session.get(EvolutionReviewCandidate, candidate_id).status == "pending"
    session.close(); engine.dispose()


def test_interrupted_publication_can_be_retried(tmp_path, monkeypatch):
    session, engine, repo, original, candidate_id = setup(tmp_path, monkeypatch)
    real_publish = auto.publish_graph_to_job_catalog
    monkeypatch.setattr(auto, "publish_graph_to_job_catalog", lambda *args: (_ for _ in ()).throw(RuntimeError("test failure")))
    success, _ = auto.apply_candidate(session, candidate_id, repository=repo)
    assert not success
    candidate = session.get(EvolutionReviewCandidate, candidate_id)
    assert candidate.status == "apply_failed"
    assert repo.get(candidate.graph_id).version_meta.status == "draft"
    monkeypatch.setattr(auto, "publish_graph_to_job_catalog", real_publish)
    success, graph_id = auto.apply_candidate(session, candidate_id, repository=repo)
    assert success and repo.get(graph_id).version_meta.status == "published"
    assert len(repo.versions_for_role(original.role.id)) == 2
    session.close(); engine.dispose()


def test_low_confidence_candidate_stays_pending(tmp_path, monkeypatch):
    session, engine, repo, original, candidate_id = setup(tmp_path, monkeypatch, low=True)
    success, reason = auto.apply_candidate(session, candidate_id, repository=repo)
    assert not success and "自动更新条件" in reason
    assert repo.latest()[0].graph_id == original.graph_id
    assert session.get(EvolutionReviewCandidate, candidate_id).status == "pending"
    session.close(); engine.dispose()


def test_failure_after_catalog_publish_is_retryable(tmp_path, monkeypatch):
    session, engine, repo, original, candidate_id = setup(tmp_path, monkeypatch)
    real_replace = repo.replace_draft
    monkeypatch.setattr(repo, "replace_draft", lambda graph: (_ for _ in ()).throw(OSError("disk failure")))
    success, _ = auto.apply_candidate(session, candidate_id, repository=repo)
    assert not success
    candidate = session.get(EvolutionReviewCandidate, candidate_id)
    graph_id = candidate.graph_id
    assert candidate.status == "apply_failed"
    assert repo.get(graph_id).version_meta.status == "draft"
    assert session.get(JobVersion, graph_id) is not None
    monkeypatch.setattr(repo, "replace_draft", real_replace)
    assert auto.apply_candidate(session, candidate_id, repository=repo) == (True, graph_id)
    assert repo.get(graph_id).version_meta.status == "published"
    session.close(); engine.dispose()
def test_recompute_routes_high_confidence_to_real_graph(tmp_path, monkeypatch):
    from app.services.role_evolution import evolution_service as module

    session, engine, repo, original, candidate_id = setup(tmp_path, monkeypatch)
    old = session.get(EvolutionReviewCandidate, candidate_id)
    change = old.snapshot["change"]
    evidence = old.snapshot["evidences"]
    session.delete(old)
    session.commit()
    summary = {
        "algorithm_version": "test-v1", "changes": [change],
        "sample_assessment": {"sufficient": True},
        "previous": {"start": "2026-01-01", "end": "2026-03-31", "raw_jd_count": 10, "skills": {}},
        "current": {"start": "2026-04-01", "end": "2026-06-30", "raw_jd_count": 10,
                    "company_count": 5, "source_count": 2, "skills": {}},
    }
    monkeypatch.setattr(module, "settings", SimpleNamespace(governance_storage_database_url=""))
    monkeypatch.setattr(auto, "settings", SimpleNamespace(knowledge_graph_store_path=repo.root, knowledge_graph_index_path=tmp_path / "index.db"))
    svc = module.RoleEvolutionService(session)
    job = module.EvolutionRole(id=original.role.id, name=original.role.name, industry="信息技术", description="岗位")
    monkeypatch.setattr(svc, "_role", lambda _: job)
    monkeypatch.setattr(svc, "_analysis", lambda _: summary)
    monkeypatch.setattr(svc, "_temporal_diffs", lambda *_: [{"id": "diff_1"}])
    monkeypatch.setattr(module, "_event", lambda item, index: {"id": item["id"]})
    svc.temporal = SimpleNamespace(evidences=lambda *_args, **_kwargs: evidence)
    result = svc.recompute(job.id)
    assert result["auto_updated_count"] == 1
    assert result["review_pending_count"] == 0
    assert result["routing_preview"]["changes"][0]["actual_action"] == "auto_applied"
    assert repo.latest()[0].market_observations[0].skill_id == "skill_python"
    session.close(); engine.dispose()
