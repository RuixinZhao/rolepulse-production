import json
from pathlib import Path
from datetime import date
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api.v1.endpoints.panorama_graph import graph as endpoints
from app.main import app
from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.repositories.data_governance.local_knowledge_graph_index import LocalKnowledgeGraphIndex
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.services.data_governance.graph_skill_timeline import build_skill_timeline


def test_skill_timeline_uses_only_linked_evidence_and_preserves_version_dates(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[1] / "examples" / "backend_engineer_v1.json"
    original = JobKnowledgeGraph.model_validate(json.loads(path.read_text(encoding="utf8")))
    repository = FileKnowledgeGraphRepository(tmp_path / "graphs")
    repository.save(original)
    payload = original.model_dump(mode="json")
    payload["graph_id"] = "backend_engineer_v2"
    payload["version_meta"].update(content_version=2, based_on=original.graph_id, status="draft", created_at="2026-08-01")
    python_req = next(edge for edge in payload["requirements"] if edge["skill_id"] == "skill_python")
    python_req["evidence_ids"] = []
    newer = JobKnowledgeGraph.model_validate(payload)
    repository.save(newer)
    index = LocalKnowledgeGraphIndex(tmp_path / "index.db")
    index.refresh(repository.latest())
    node = next(match for match in index.search("Python") if match.kind == "skill" and match.label == "Python")
    sources = index.skill_sources(node.node_id)
    assert sources is not None
    result = build_skill_timeline(node.node_id, sources, repository.all_versions())
    assert [version["graph_id"] for version in result["versions"]] == [newer.graph_id, original.graph_id]
    assert result["versions"][0]["version_created_at"] == "2026-08-01"
    assert result["versions"][0]["evidence_dates"] == []
    source_ids = next(edge.evidence_ids for edge in original.requirements if edge.skill_id == "skill_python")
    expected_dates = sorted({ev.observed_at for ev in original.evidences if ev.id in source_ids})
    assert result["versions"][1]["evidence_dates"] == expected_dates
    assert result["first_evidence_date"] == expected_dates[0]
    assert "发布日期或采集日期" in result["date_note"]
    future = build_skill_timeline(node.node_id, sources, repository.all_versions(), today=date(2026, 1, 1))
    assert future["future_evidence_date_count"] == len(expected_dates)
    assert all(ev["is_future"] for version in future["versions"] for ev in version["evidences"])
    assert index.skill_sources("role:not-a-skill") is None

    monkeypatch.setattr(endpoints, "graph_index", index)
    monkeypatch.setattr(endpoints, "_refresh_local_graph_index", lambda: repository.latest())
    monkeypatch.setattr(endpoints, "sync_manager", SimpleNamespace(repository=repository))
    with TestClient(app) as client:
        params = {"node_id": node.node_id}
        assert client.get("/api/v1/graph/skill-timeline", params=params).status_code == 401
        from app.api.dependencies import get_current_user
        from app.services.auth import ROLE_ADMIN, ROLE_USER
        for role in (ROLE_USER, ROLE_ADMIN):
            app.dependency_overrides[get_current_user] = lambda role=role: SimpleNamespace(role=role)
            try:
                response = client.get("/api/v1/graph/skill-timeline", params=params)
                assert response.status_code == 200
                expected = [v for v in result["versions"] if role == ROLE_ADMIN or v["status"] == "published"]
                assert response.json()["versions"] == expected
                assert client.get("/api/v1/graph/skill-timeline", params={"node_id": "missing"}).status_code == 404
            finally:
                app.dependency_overrides.pop(get_current_user)


def test_unrelated_role_with_same_skill_id_is_not_mixed(tmp_path):
    path = Path(__file__).resolve().parents[1] / "examples" / "backend_engineer_v1.json"
    graph = JobKnowledgeGraph.model_validate(json.loads(path.read_text(encoding="utf8")))
    other = graph.model_copy(update={
        "graph_id": "other_role_v1",
        "role": graph.role.model_copy(update={"id": "role_other", "name": "另一岗位"}),
    })
    sources = [{"graph_id": graph.graph_id, "skill_id": "skill_python", "role_id": graph.role.id, "role_name": graph.role.name}]
    result = build_skill_timeline("skill:python", sources, [graph, other])
    assert [item["graph_id"] for item in result["versions"]] == [graph.graph_id]
