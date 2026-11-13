import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.base import Base
from app.db.session import get_db
from app.domain.matching_diagnosis.models import CapabilityModel, JobVersion
from app.api.v1.endpoints.panorama_graph import graph as endpoints
from app.main import app
from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.repositories.data_governance.local_knowledge_graph_index import LocalKnowledgeGraphIndex
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[1] / "examples" / "backend_engineer_v1.json"
    graph = JobKnowledgeGraph.model_validate(json.loads(path.read_text(encoding="utf-8")))
    repository = FileKnowledgeGraphRepository(tmp_path / "graphs")
    repository.save(graph)
    monkeypatch.setattr(endpoints, "_repository", lambda: repository)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(role="ROLE_ADMIN")
    yield TestClient(app), repository, graph, tmp_path
    app.dependency_overrides.clear()


def test_draft_collection_lifecycle_and_reference_validation(workspace):
    client, repository, original, _ = workspace
    base = "/api/v1/graph/knowledge-graphs"
    response = client.post(f"{base}/{original.graph_id}/drafts")
    assert response.status_code == 200, response.text
    draft = response.json()
    assert draft["graph_id"] == "backend_engineer_v2"
    assert repository.get(original.graph_id) == original
    path = f"{base}/{draft['graph_id']}/collections"

    skill = client.post(f"{path}/skills", json={"name": "Kubernetes", "aliases": [], "category": "tool"})
    assert skill.status_code == 201, skill.text
    skill_id = next(item["id"] for item in skill.json()["skills"] if item["name"] == "Kubernetes")
    responsibility = client.post(f"{path}/responsibilities", json={"name": "Operate cluster", "description": "Operate services", "evidence_ids": []})
    assert responsibility.status_code == 201, responsibility.text
    resp_id = next(item["id"] for item in responsibility.json()["responsibilities"] if item["name"] == "Operate cluster")
    evidence = client.post(f"{path}/evidences", json={"source_type": "jd", "source_ref": "test-source", "company": None, "observed_at": "2026-01-01", "stance": "support", "excerpt": "Requires Kubernetes", "confidence": 0.8})
    assert evidence.status_code == 201, evidence.text
    evidence_id = next(item["id"] for item in evidence.json()["evidences"] if item["source_ref"] == "test-source")
    requirement = client.post(f"{path}/requirements", json={"skill_id": skill_id, "required_level": 2, "requirement_type": "required", "weight": 0.7, "evidence_ids": [evidence_id]})
    assert requirement.status_code == 201, requirement.text
    req_id = next(item["id"] for item in requirement.json()["requirements"] if item["skill_id"] == skill_id)
    assert any(item["target_skill_id"] == skill_id and item["change_type"] == "added" for item in requirement.json()["version_meta"]["change_summary"])
    relation = client.post(f"{path}/responsibility-skills", json={"responsibility_id": resp_id, "skill_id": skill_id})
    assert relation.status_code == 201, relation.text
    prerequisite = client.post(f"{path}/prerequisites", json={"from_skill_id": "skill_python", "to_skill_id": skill_id, "evidence_ids": []})
    assert prerequisite.status_code == 201, prerequisite.text
    adjacent = client.post(f"{path}/related-roles", json={"to_role_id": "role_cloud_engineer", "relation_type": "transition_to", "similarity": 0.6, "note": "", "evidence_ids": []})
    assert adjacent.status_code == 201, adjacent.text
    changed = client.patch(f"{path}/requirements/{req_id}", json={"weight": 0.9})
    assert changed.status_code == 200, changed.text
    assert next(item for item in changed.json()["requirements"] if item["id"] == req_id)["weight"] == 0.9
    assert client.delete(f"{path}/evidences/{evidence_id}").status_code == 409
    removed = client.delete(f"{path}/skills/{skill_id}")
    assert removed.status_code == 200, removed.text
    data = removed.json()
    assert not any(item["skill_id"] == skill_id for item in data["requirements"])
    assert not any(item["skill_id"] == skill_id for item in data["responsibility_skills"])
    assert not any(item["target_skill_id"] == skill_id for item in data["version_meta"]["change_summary"])
    assert client.delete(f"{path}/evidences/{evidence_id}").status_code == 200
    assert client.delete(f"{base}/{draft['graph_id']}").status_code == 204
    assert repository.get(original.graph_id) == original
    assert repository.get(draft["graph_id"]) is None


def test_validation_permissions_and_no_mutation_on_error(workspace):
    client, repository, original, _ = workspace
    base = "/api/v1/graph/knowledge-graphs"
    draft = client.post(f"{base}/{original.graph_id}/drafts").json()
    before = repository.get(draft["graph_id"])
    response = client.post(f"{base}/{draft['graph_id']}/collections/prerequisites", json={"from_skill_id": "skill_python", "to_skill_id": "skill_python", "evidence_ids": []})
    assert response.status_code == 422
    assert repository.get(draft["graph_id"]) == before
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(role="ROLE_HR")
    assert client.post(f"{base}/{draft['graph_id']}/collections/skills", json={"name": "No access", "aliases": [], "category": "tool"}).status_code == 403


def test_index_detects_draft_content_changes(workspace):
    client, repository, original, tmp_path = workspace
    draft = client.post(f"/api/v1/graph/knowledge-graphs/{original.graph_id}/drafts").json()
    index = LocalKnowledgeGraphIndex(tmp_path / "index.db")
    assert index.refresh(repository.latest()) is True
    response = client.patch(f"/api/v1/graph/knowledge-graphs/{draft['graph_id']}/role", json={"name": "Unique updated role"})
    assert response.status_code == 200, response.text
    assert index.refresh(repository.latest()) is True
    assert any(item.label == "Unique updated role" for item in index.search("Unique updated role"))


def test_publish_writes_persisted_graph_and_job_catalog(workspace, monkeypatch):
    client, repository, original, tmp_path = workspace
    engine = create_engine(f"sqlite:///{(tmp_path / 'catalog.db').as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    def get_session():
        with Session(engine) as session:
            yield session
    app.dependency_overrides[get_db] = get_session
    monkeypatch.setattr(endpoints, "_refresh_graph_projections", lambda graph, warnings: None)
    base = "/api/v1/graph/knowledge-graphs"
    draft = client.post(f"{base}/{original.graph_id}/drafts").json()
    response = client.post(f"{base}/{draft['graph_id']}/publish")
    assert response.status_code == 200, response.text
    assert repository.get(draft["graph_id"]).version_meta.status == "published"
    with Session(engine) as session:
        assert session.get(JobVersion, draft["graph_id"]) is not None
        assert session.get(CapabilityModel, f"capability_{original.role.id}") is not None
    assert client.patch(f"{base}/{draft['graph_id']}/role", json={"name": "No change"}).status_code == 409
    engine.dispose()
