from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.api.v1.endpoints.auth import auth_error_handler
from app.api.v1.endpoints.emerging_role_radar import role_prototypes
from app.db.base import Base
from app.db.session import get_db
from app.services.auth import AuthError
from app.services.emerging_role_radar.prototype_definition import PrototypeDefinitionService


def item(candidate_id="prototype_a", capabilities=None, responsibilities=None, evidence_ids=("a", "b")):
    feature = lambda text: {"text": text, "evidence": []}
    return {
        "id": candidate_id, "suggested_name": "图谱治理工程师", "name_kind": "model_suggested",
        "responsibilities": [feature(x) for x in (responsibilities or ["治理数据"])],
        "capabilities": [feature(x) for x in (capabilities or ["Python", "图谱核验"])],
        "scenarios": [], "evidences": [{"source_document_id": x} for x in evidence_ids],
        "first_observed_at": "2026-01-01", "last_observed_at": "2026-02-01",
    }


def report(candidate):
    return {"schema_version": "role-prototype-radar.v1", "items": [candidate]}


def test_manual_edit_source_refresh_history_reset_and_conflict(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'prototype.db').as_posix()}")
    Base.metadata.create_all(engine)
    admin = SimpleNamespace(id="admin", display_name="专家")
    with Session(engine) as session:
        service = PrototypeDefinitionService(session)
        original = item()
        initial = service.enrich(report(original))["items"][0]
        assert initial["definition"]["required_skills"] == []
        assert initial["definition"]["preferred_skills"] == []
        assert [feature["text"] for feature in initial["unclassified_skills"]] == ["Python", "图谱核验"]
        data = {**initial["definition"], "summary": "负责人工作定义", "required_skills": ["Python"]}
        saved = service.save(report(original), original["id"], data, 0, admin)
        assert saved["definition"]["required_skills"] == ["Python"]
        assert saved["definition_meta"]["manual_fields"] == ["required_skills", "summary"]
        assert saved["definition"]["core_responsibilities"] == ["治理数据"]
        with pytest.raises(AuthError) as conflict:
            service.save(report(original), original["id"], data, 0, admin)
        assert conflict.value.http_status == 409

        newer = item("prototype_b", responsibilities=["治理数据", "维护质量"], capabilities=["Python", "图谱核验", "审计"])
        service.synchronize(report(newer))
        updated = service.enrich(report(newer))["items"][0]
        assert updated["definition_meta"]["version"] == 2
        assert updated["definition"]["summary"] == "负责人工作定义"
        assert updated["definition"]["required_skills"] == ["Python"]
        assert updated["definition"]["core_responsibilities"] == ["治理数据", "维护质量"]
        assert [f["text"] for f in updated["unclassified_skills"]] == ["图谱核验", "审计"]
        history = service.history(report(newer), newer)
        assert [row["action"] for row in history] == ["source_refresh", "human_edit"]
        assert history[1]["source_snapshot"]["id"] == "prototype_a"
        reset = service.save(report(newer), newer["id"], updated["definition"], 2, admin, ["required_skills"])
        assert reset["definition"]["required_skills"] == []
        assert "required_skills" not in reset["definition_meta"]["manual_fields"]
        assert reset["definition"]["summary"] == "负责人工作定义"
    engine.dispose()


def test_unrelated_or_ambiguous_candidates_never_inherit_edits(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'prototype.db').as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        service = PrototypeDefinitionService(session)
        original = item()
        value = service.enrich(report(original))["items"][0]["definition"]
        value["summary"] = "只属于原雏形"
        service.save(report(original), original["id"], value, 0, SimpleNamespace(id="admin", display_name="专家"))
        unrelated = item("prototype_other", evidence_ids=("x", "y"))
        assert service.enrich(report(unrelated))["items"][0]["definition"]["summary"] == ""
        different_role = {**item("prototype_diff"), "suggested_name": "不同的岗位"}
        assert service.enrich(report(different_role))["items"][0]["definition"]["summary"] == ""
        archived = service.archived(report(unrelated))
        assert len(archived) == 1
        assert archived[0]["definition"]["summary"] == "只属于原雏形"
        assert service.history(report(unrelated), {"id": archived[0]["id"]})[0]["definition"]["summary"] == "只属于原雏形"
        ambiguous = {"items": [item("prototype_b", evidence_ids=("a", "b")), item("prototype_c", evidence_ids=("a", "b"))]}
        result = service.enrich(ambiguous)
        assert all(entry["definition"]["summary"] == "" for entry in result["items"])
        with pytest.raises(AuthError):
            service.save(ambiguous, "prototype_b", result["items"][0]["definition"], 0, SimpleNamespace(id="admin", display_name="专家"))
    engine.dispose()


def test_definition_endpoints_permissions_and_validation(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'prototype.db').as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    app = FastAPI()
    app.include_router(role_prototypes.router, prefix="/role-prototypes")
    app.add_exception_handler(AuthError, auth_error_handler)
    def session_override():
        with Session(engine) as session:
            yield session
    app.dependency_overrides[get_db] = session_override
    current_role = {"value": "ROLE_HR"}
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u", display_name="专家", role=current_role["value"])
    source = item()
    monkeypatch.setattr(role_prototypes, "read_prototype_report", lambda _: report(source))
    with TestClient(app) as client:
        initial = client.get("/role-prototypes").json()["data"]["items"][0]
        payload = {**initial["definition"], "expected_version": 0, "required_skills": ["Python"]}
        assert client.put("/role-prototypes/prototype_a/definition", json=payload).status_code == 403
        current_role["value"] = "ROLE_ADMIN"
        bad = {**payload, "preferred_skills": ["python"]}
        assert client.put("/role-prototypes/prototype_a/definition", json=bad).status_code == 422
        response = client.put("/role-prototypes/prototype_a/definition", json=payload)
        assert response.status_code == 200, response.text
        assert response.json()["data"]["definition"]["required_skills"] == ["Python"]
        assert client.put("/role-prototypes/prototype_a/definition", json=payload).status_code == 409
        history = client.get("/role-prototypes/prototype_a/definition-history").json()["data"]
        assert len(history) == 1 and history[0]["actor_name"] == "专家"
        monkeypatch.setattr(role_prototypes, "read_prototype_report", lambda _: report(item("new_candidate", evidence_ids=("x", "y"))))
        archived = client.get("/role-prototypes/definitions/archive").json()["data"]
        assert len(archived) == 1 and archived[0]["definition"]["required_skills"] == ["Python"]
        assert len(client.get("/role-prototypes/" + archived[0]["id"] + "/definition-history").json()["data"]) == 1
        changed_source = item("prototype_b", responsibilities=["治理数据", "维护质量"])
        monkeypatch.setattr(role_prototypes.prototype_tasks, "get", lambda _: {"status": "success", "result": report(changed_source)})
        task = client.get("/role-prototypes/discovery-tasks/task").json()["data"]
        refreshed = task["result"]["items"][0]
        assert refreshed["definition"]["required_skills"] == ["Python"]
        assert refreshed["definition"]["core_responsibilities"] == ["治理数据", "维护质量"]
        assert refreshed["definition_meta"]["source_changed"] is True
    engine.dispose()

def test_discovery_task_synchronizes_completed_report():
    import asyncio
    from app.services.emerging_role_radar.prototype_radar import PrototypeDiscoveryTasks

    generated = report(item())
    delivered = []
    tasks = PrototypeDiscoveryTasks(SimpleNamespace(), report_callback=delivered.append)

    class Radar:
        async def discover(self, evidence_task_id):
            assert evidence_task_id == "source_task"
            return generated

    tasks._radar = Radar()
    tasks._tasks["task"] = {"status": "pending"}
    asyncio.run(tasks._run("task", "source_task"))
    assert delivered == [generated]
    assert tasks.get("task")["status"] == "success"
