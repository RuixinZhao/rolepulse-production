import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.api.v1.endpoints.panorama_graph import graph as graph_api
from app.db.base import Base
from app.db.session import get_db
from app.domain.matching_diagnosis.models import JobVersion
from app.main import app
from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.services.data_governance.graph_governance import GraphGovernanceService
from app.services.data_governance.skill_weights import WeightConflict, WeightPublication, publish_weights, weight_snapshot


@pytest.fixture
def store(tmp_path, monkeypatch):
    repo = FileKnowledgeGraphRepository(tmp_path / "graphs")
    payload = json.loads((Path(__file__).resolve().parents[1] / "examples/backend_engineer_v1.json").read_text())
    payload["version_meta"]["effective_from"] = None
    original = JobKnowledgeGraph.model_validate(payload)
    repo.save(original)
    engine = create_engine(f"sqlite:///{tmp_path}/catalog.db", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    def session():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[get_db] = session
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(role="ROLE_ADMIN", id="expert-1")
    monkeypatch.setattr(graph_api, "_repository", lambda: repo)
    monkeypatch.setattr(graph_api, "_refresh_graph_projections", lambda *_: None)
    try:
        yield TestClient(app), repo, engine, original
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


BASE = "/api/v1/graph/weights/roles/role_backend_engineer"


def change():
    return {"expected_graph_id": "backend_engineer_v1", "reason": "按两项技能的招聘证据调整本版要求",
            "changes": [{"skill_id": "skill_http", "weight": 0.74, "evidence_ids": ["ev_000002"]},
                        {"skill_id": "skill_fastapi", "weight": 0.90, "evidence_ids": ["ev_000001"]}]}


def test_publish_batch_replay_history_and_catalogue(store):
    client, repo, engine, original = store
    assert client.get("/api/v1/graph/weights/roles").json()["items"][0]["role_id"] == original.role.id
    response = client.post(BASE + "/publish", json=change())
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["version"] == 2 and data["total_weight"] == pytest.approx(2.64)
    assert sum(s["share"] for s in data["skills"]) == pytest.approx(1)
    assert client.post(BASE + "/publish", json=change()).json()["graph_id"] == data["graph_id"]
    assert len(repo.versions_for_role(original.role.id)) == 2 and repo.get(original.graph_id) == original
    pts = client.get(BASE + "/skills/skill_http/history").json()["points"]
    assert pts[0]["published_at"] is None and pts[0]["effective_from"] is None
    assert pts[1]["published_at"] and pts[1]["effective_from"]
    assert pts[1]["reason"] == change()["reason"] and pts[1]["evidence_ids"] == ["ev_000002"]
    assert repo.publication_record(repo.get(data["graph_id"]))["actor_id"] == "expert-1"
    neutral = client.get(BASE + "/skills/skill_python/history").json()["points"]
    assert neutral[0]["weight"] == neutral[1]["weight"] and neutral[0]["share"] != neutral[1]["share"]
    with Session(engine) as db:
        model = db.get(JobVersion, data["graph_id"])
        assert {x["skill_id"]: x["importance"] for x in model.requirements}["skill_http"] == 0.74


def test_drafts_and_roles_are_isolated(store):
    client, repo, _, original = store
    draft = GraphGovernanceService(repo).create_draft(original.graph_id)
    assert client.get(BASE).json()["has_pending_draft"]
    assert client.post(BASE + "/publish", json=change()).status_code == 409
    assert repo.get(draft.graph_id) == draft
    for role in ("ROLE_HR", "ROLE_PERSONAL"):
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(role=role, id="u")
        snapshot = client.get(BASE).json()
        assert snapshot["graph_id"] == original.graph_id and not snapshot["has_pending_draft"]
        assert len(client.get(BASE + "/skills/skill_python/history").json()["points"]) == 1
        assert client.post(BASE + "/publish", json=change()).status_code == 403
    app.dependency_overrides.pop(get_current_user)
    assert client.get(BASE).status_code == 401


@pytest.mark.parametrize("skill,value,evidence", [
    ("skill_http", 0.8, ["ev_000002"]), ("skill_http", 0.7, ["ev_000001"]),
    ("skill_http", 0.7, []), ("skill_missing", 0.7, ["ev_000002"]), ("skill_http", True, ["ev_000002"]),
    ("skill_http", -0.1, ["ev_000002"]), ("skill_http", 1.1, ["ev_000002"]),
])
def test_invalid_edit_writes_nothing(store, skill, value, evidence):
    client, repo, _, original = store
    req = change()
    req["changes"] = [{"skill_id": "skill_python", "weight": 0.95, "evidence_ids": ["ev_000001"]},
                      {"skill_id": skill, "weight": value, "evidence_ids": evidence}]
    assert client.post(BASE + "/publish", json=req).status_code == 422
    assert repo.versions_for_role(original.role.id) == (original,)


def test_concurrent_publication_and_interrupted_file_commit(store, monkeypatch):
    _, repo, engine, original = store
    req = WeightPublication.model_validate(change())
    initial_save = repo.save
    def interrupted(*args, **kwargs):
        raise OSError("disk unavailable")
    monkeypatch.setattr(repo, "save", interrupted)
    with Session(engine) as db:
        with pytest.raises(OSError):
            publish_weights(repo, db, original.role.id, req, "expert")
    assert repo.get("backend_engineer_v2") is None
    assert repo.weight_intent_path(original.role.id).exists()
    monkeypatch.setattr(repo, "save", initial_save)
    with pytest.raises(FileExistsError):
        GraphGovernanceService(repo).create_draft(original.graph_id)
    with Session(engine) as db:
        updated = publish_weights(repo, db, original.role.id, req, "expert")
    assert updated.graph_id == "backend_engineer_v2" and not repo.weight_intent_path(original.role.id).exists()
    def revise(amount):
        data = change()
        data["expected_graph_id"] = updated.graph_id
        data["changes"] = [{"skill_id": "skill_http", "weight": amount, "evidence_ids": ["ev_000002"]}]
        with Session(engine) as db:
            try:
                return publish_weights(FileKnowledgeGraphRepository(repo.root), db, original.role.id,
                                       WeightPublication.model_validate(data), "expert").graph_id
            except WeightConflict:
                return "conflict"
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(revise, [0.70, 0.68])) == ["backend_engineer_v3", "conflict"]


def test_zero_and_unexplained_edits(store):
    client, repo, _, original = store
    doc = original.model_copy(deep=True)
    for row in doc.requirements:
        row.weight = 0
    assert all(row["share"] is None for row in weight_snapshot(doc)["skills"])
    body = change()
    body["changes"] = [{"skill_id": r.skill_id, "weight": 0, "evidence_ids": r.evidence_ids} for r in original.requirements]
    assert client.post(BASE + "/publish", json=body).status_code == 422
    body = change()
    body["reason"] = " "
    assert client.post(BASE + "/publish", json=body).status_code == 422
    assert repo.get("backend_engineer_v2") is None
