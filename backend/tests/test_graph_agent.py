import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints.panorama_graph import agent
from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.services.data_governance.graph_agent import interpret, sign_plan, verify_plan
from app.services.data_governance.knowledge_graph_mutation import KnowledgeGraphMutationService


def test_interprets_examples_and_rejects_negation():
    roles = ["后端工程师"]
    assert interpret("我想要增加后端工程师岗位的Kubernetes技能", roles) == {
        "action": "add_skill", "role_name": "后端工程师", "skill_name": "Kubernetes",
    }
    assert interpret("把后端工程师回退到v1版本", roles) == {
        "action": "rollback", "role_name": "后端工程师", "version": 1,
    }
    assert interpret("不要给后端工程师增加Python技能", roles) is None
    assert interpret("把后端工程师的Python改为Java", roles) is None
    assert interpret("删除后端工程师的Python技能并添加Java技能", roles) is None


def test_token_is_bound_to_user_and_detects_tampering():
    token = sign_plan({"action": "rollback"}, "user-a", "test-secret")
    assert verify_plan(token, "user-a", "test-secret")["action"] == "rollback"
    with pytest.raises(ValueError):
        verify_plan(token, "user-b", "test-secret")
    with pytest.raises(ValueError):
        verify_plan(token[:-4] + "AAAA", "user-a", "test-secret")


def test_plan_then_add_and_rollback_preserves_history(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[1] / "examples" / "backend_engineer_v1.json"
    original = JobKnowledgeGraph.model_validate(json.loads(example.read_text(encoding="utf-8")))
    repo = FileKnowledgeGraphRepository(tmp_path)
    repo.save(original)
    monkeypatch.setattr(agent, "sync_manager", SimpleNamespace(repository=repo))
    monkeypatch.setattr(agent, "mutation_service", KnowledgeGraphMutationService(repo))
    monkeypatch.setattr(agent, "_refresh_graph_projections", lambda graph, warnings: None)
    user = SimpleNamespace(id="test-admin", role="ROLE_ADMIN")
    add = asyncio.run(agent.plan_operation(agent.AgentRequest(text=f"给{original.role.name}增加 Kubernetes 技能"), user))
    assert repo.latest()[0].graph_id == original.graph_id
    result = agent.execute_operation(agent.ExecuteRequest(token=add["token"]), user)
    updated = repo.get(result["graph_id"])
    skill = next(s for s in updated.skills if s.name == "Kubernetes")
    requirement = next(r for r in updated.requirements if r.skill_id == skill.id)
    assert requirement.role_id == original.role.id
    assert requirement.evidence_ids == []
    assert updated.version_meta.status == "draft"
    assert repo.get(original.graph_id) == original
    with pytest.raises(HTTPException):
        agent.execute_operation(agent.ExecuteRequest(token=add["token"]), user)
    rollback = asyncio.run(agent.plan_operation(agent.AgentRequest(text=f"将{original.role.name}回退到v1版本"), user))
    restored = agent.execute_operation(agent.ExecuteRequest(token=rollback["token"]), user)
    assert all(s.name != "Kubernetes" for s in repo.get(restored["graph_id"]).skills)
    assert repo.get(result["graph_id"]) == updated


def test_plan_rejects_non_admin():
    with pytest.raises(HTTPException) as error:
        asyncio.run(agent.plan_operation(agent.AgentRequest(text="给后端工程师增加技能"), SimpleNamespace(id="hr", role="ROLE_HR")))
    assert error.value.status_code == 403


def test_query_rename_weight_delete_and_stale_plan(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[1] / "examples" / "backend_engineer_v1.json"
    original = JobKnowledgeGraph.model_validate(json.loads(example.read_text(encoding="utf-8")))
    repo = FileKnowledgeGraphRepository(tmp_path)
    repo.save(original)
    monkeypatch.setattr(agent, "sync_manager", SimpleNamespace(repository=repo))
    monkeypatch.setattr(agent, "mutation_service", KnowledgeGraphMutationService(repo))
    monkeypatch.setattr(agent, "_refresh_graph_projections", lambda graph, warnings: None)
    admin = SimpleNamespace(id="admin", role="ROLE_ADMIN")
    hr = SimpleNamespace(id="hr", role="ROLE_HR")
    role = original.role.name

    query = asyncio.run(agent.plan_operation(agent.AgentRequest(text=f"查询{role}有哪些技能"), hr))
    assert query["kind"] == "query" and query["token"] is None
    assert any("Python" in line for line in query["details"])

    rename = asyncio.run(agent.plan_operation(agent.AgentRequest(text=f"将{role}的Python技能改名为Python工程化"), admin))
    result = agent.execute_operation(agent.ExecuteRequest(token=rename["token"]), admin)
    assert any(item.name == "Python工程化" for item in repo.get(result["graph_id"]).skills)
    weight = asyncio.run(agent.plan_operation(agent.AgentRequest(text=f"把{role}的Python工程化技能权重改为0.5"), admin))
    weighted = agent.execute_operation(agent.ExecuteRequest(token=weight["token"]), admin)
    assert next(item.weight for item in repo.get(weighted["graph_id"]).requirements if item.skill_id == "skill_python") == 0.5

    remove = asyncio.run(agent.plan_operation(agent.AgentRequest(text=f"删除{role}的Python工程化技能"), admin))
    removed = agent.execute_operation(agent.ExecuteRequest(token=remove["token"]), admin)
    assert not any(item.id == "skill_python" for item in repo.get(removed["graph_id"]).skills)
    assert any(item.id == "skill_python" for item in repo.get(weighted["graph_id"]).skills)

    pending = asyncio.run(agent.plan_operation(agent.AgentRequest(text=f"给{role}增加监控技能"), admin))
    latest = repo.get(removed["graph_id"])
    changed = latest.model_copy(update={"role": latest.role.model_copy(update={"definition": "其他人修改了当前草稿"})})
    repo.replace_draft(changed)
    with pytest.raises(HTTPException) as error:
        agent.execute_operation(agent.ExecuteRequest(token=pending["token"]), admin)
    assert "图谱内容已变化" in error.value.detail


def test_natural_language_add_responsibility(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[1] / "examples" / "backend_engineer_v1.json"
    original = JobKnowledgeGraph.model_validate(json.loads(example.read_text(encoding="utf-8")))
    repo = FileKnowledgeGraphRepository(tmp_path)
    repo.save(original)
    monkeypatch.setattr(agent, "sync_manager", SimpleNamespace(repository=repo))
    monkeypatch.setattr(agent, "mutation_service", KnowledgeGraphMutationService(repo))
    monkeypatch.setattr(agent, "_refresh_graph_projections", lambda graph, warnings: None)
    user = SimpleNamespace(id="admin", role="ROLE_ADMIN")
    command = f"给{original.role.name}增加部署服务职责，说明：维护发布流程"
    plan = asyncio.run(agent.plan_operation(agent.AgentRequest(text=command), user))
    result = agent.execute_operation(agent.ExecuteRequest(token=plan["token"]), user)
    assert any(item.name == "部署服务" and item.description == "维护发布流程" for item in repo.get(result["graph_id"]).responsibilities)


def test_natural_language_updates_fields_and_requirement(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[1] / "examples" / "backend_engineer_v1.json"
    original = JobKnowledgeGraph.model_validate(json.loads(example.read_text(encoding="utf-8")))
    repo = FileKnowledgeGraphRepository(tmp_path)
    repo.save(original)
    monkeypatch.setattr(agent, "sync_manager", SimpleNamespace(repository=repo))
    monkeypatch.setattr(agent, "mutation_service", KnowledgeGraphMutationService(repo))
    monkeypatch.setattr(agent, "_refresh_graph_projections", lambda graph, warnings: None)
    user = SimpleNamespace(id="admin", role="ROLE_ADMIN")
    role = original.role.name
    for command in (f"把{role}的岗位定义改为负责开发和维护系统", f"把{role}的Python技能等级改为L2", f"把{role}的Python技能设为可选"):
        plan = asyncio.run(agent.plan_operation(agent.AgentRequest(text=command), user))
        result = agent.execute_operation(agent.ExecuteRequest(token=plan["token"]), user)
    latest = repo.get(result["graph_id"])
    assert latest.role.definition == "负责开发和维护系统"
    requirement = next(item for item in latest.requirements if item.skill_id == "skill_python")
    assert requirement.required_level == 2 and requirement.requirement_type == "optional"


def test_model_fallback_validates_literal_targets(monkeypatch):
    class Client:
        async def generate_json(self, **kwargs):
            return {"action": "rename_node", "role_name": "后端工程师", "node_name": "Python", "node_kind": "skill", "new_name": "虚构技能"}
    monkeypatch.setattr(agent, "sync_manager", SimpleNamespace(_default_client=lambda: Client()))
    assert asyncio.run(agent._model_interpret("把后端工程师的Python技能修改一下", ["后端工程师"])) is None

def test_query_same_name_roles_shows_both_but_mutation_stays_blocked(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[1] / "examples" / "backend_engineer_v1.json"
    original = JobKnowledgeGraph.model_validate(json.loads(example.read_text(encoding="utf-8")))
    payload = original.model_dump(mode="json")
    old_role_id = payload["role"]["id"]
    payload["graph_id"] = "other_backend_v1"
    payload["role"]["id"] = "role_other_backend"
    for requirement in payload["requirements"]:
        requirement["role_id"] = payload["role"]["id"]
        requirement["id"] = requirement["id"].replace("backend_engineer", "other_backend")
    for relation in payload["related_roles"]:
        if relation["from_role_id"] == old_role_id:
            relation["from_role_id"] = payload["role"]["id"]
            relation["id"] = relation["id"].replace("backend_engineer", "other_backend")
    alternate = JobKnowledgeGraph.model_validate(payload)
    repo = FileKnowledgeGraphRepository(tmp_path)
    repo.save(original)
    repo.save(alternate)
    monkeypatch.setattr(agent, "sync_manager", SimpleNamespace(repository=repo))
    monkeypatch.setattr(agent, "mutation_service", KnowledgeGraphMutationService(repo))
    user = SimpleNamespace(id="admin", role="ROLE_ADMIN")
    role = original.role.name
    with pytest.raises(HTTPException) as ambiguous:
        asyncio.run(agent.plan_operation(agent.AgentRequest(text=f"查询{role}的技能权重"), user))
    assert ambiguous.value.status_code == 409
    selected = asyncio.run(agent.plan_operation(agent.AgentRequest(text="查看当前岗位的技能权重占比", weight_role_id=alternate.role.id), user))
    assert selected["graph_id"] == alternate.graph_id and selected["token"] is None
    result = asyncio.run(agent.plan_operation(agent.AgentRequest(text=f"查询{role}有哪些技能"), user))
    assert result["kind"] == "query"
    assert result["token"] is None
    assert all(any(graph_id in line for line in result["details"]) for graph_id in [original.graph_id, alternate.graph_id])
    assert sum("Python" in line for line in result["details"]) == 2
    with pytest.raises(HTTPException) as error:
        asyncio.run(agent.plan_operation(agent.AgentRequest(text=f"给{role}增加Rust技能"), user))
    assert error.value.status_code == 409
    assert "不唯一" in error.value.detail


def test_relation_lookup_and_exact_selected_write(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[1] / "examples" / "backend_engineer_v1.json"
    original = JobKnowledgeGraph.model_validate_json(example.read_text())
    repo = FileKnowledgeGraphRepository(tmp_path)
    repo.save(original)
    monkeypatch.setattr(agent, "sync_manager", SimpleNamespace(repository=repo))
    monkeypatch.setattr(agent, "mutation_service", KnowledgeGraphMutationService(repo))
    monkeypatch.setattr(agent, "_refresh_graph_projections", lambda *_: None)
    admin = SimpleNamespace(id="expert", role="ROLE_ADMIN")
    hr = SimpleNamespace(id="hr", role="ROLE_HR")

    def query(text):
        return asyncio.run(agent.plan_operation(agent.AgentRequest(text=text), hr))

    assert not query("c++和什么岗位有关系")["targets"]
    assert query("哪些岗位需要 Python3？")["targets"][0]["node_id"] == "skill_python"
    req = agent.SelectedSkillRequest(graph_id=original.graph_id, action="add_skill", name="C++", category="programming_language")
    with pytest.raises(HTTPException) as error:
        agent.selected_skill_plan(req, hr)
    assert error.value.status_code == 403
    token = agent.selected_skill_plan(req, admin)["token"]
    with pytest.raises(HTTPException) as error:
        agent.execute_operation(agent.ExecuteRequest(token=token), hr)
    assert error.value.status_code == 403
    changed = agent.execute_operation(agent.ExecuteRequest(token=token), admin)
    hit, = query("c++和什么岗位有关系")["targets"]
    assert hit["node_id"] == changed["node_id"] and hit["graph_id"] == changed["graph_id"]
    assert hit["status"] == "draft" and hit["evidence_count"] == 0
    selected = agent.SelectedSkillRequest(graph_id=hit["graph_id"], node_id=hit["node_id"], action="update_weight", weight=0.9)
    plan = agent.selected_skill_plan(selected, admin)
    assert hit["weight"] == 0.5
    agent.execute_operation(agent.ExecuteRequest(token=plan["token"]), admin)
    assert query("哪些岗位需要 C++")["targets"][0]["weight"] == 0.9
    assert query("哪些岗位需要 C")["targets"] == []
    assert repo.get(original.graph_id) == original
    with pytest.raises(HTTPException) as error:
        query("查询后端工程师版本")
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        query("这句话没有明确的查询目标")
    assert error.value.status_code == 422


def test_hr_cannot_start_build():
    from app.api.v1.endpoints.panorama_graph.graph import create_knowledge_graph_sync_task
    with pytest.raises(HTTPException) as error:
        create_knowledge_graph_sync_task(None, SimpleNamespace(role="ROLE_HR"))
    assert error.value.status_code == 403


def test_published_weight_queries_are_read_only_and_normalize_over_the_entire_role(tmp_path, monkeypatch):
    original = JobKnowledgeGraph.model_validate_json(
        (Path(__file__).resolve().parents[1] / "examples" / "backend_engineer_v1.json").read_text()
    )
    repo = FileKnowledgeGraphRepository(tmp_path)
    repo.save(original)
    # HR and expert look up the same published weights even when a newer draft differs.
    draft = original.model_copy(deep=True)
    draft.graph_id = "backend_engineer_v2"
    draft.version_meta.status = "draft"
    draft.version_meta.content_version = 2
    draft.version_meta.based_on = original.graph_id
    draft.requirements[0].weight = 0
    repo.save(draft)
    monkeypatch.setattr(agent, "sync_manager", SimpleNamespace(repository=repo))
    monkeypatch.setattr(agent, "_model_interpret", lambda *_: pytest.fail("A weight query must not call a model"))

    def ask(text, role, selected_role=None):
        payload = agent.AgentRequest(text=text, weight_role_id=selected_role)
        return asyncio.run(agent.plan_operation(payload, SimpleNamespace(id="tester", role=role)))

    total = sum(edge.weight for edge in original.requirements)
    for user_role in ("ROLE_HR", "ROLE_ADMIN"):
        answer = ask(f"查看{original.role.name}的技能权重占比", user_role)
        assert answer["token"] is None and answer["kind"] == "query"
        assert answer["graph_id"] == original.graph_id
        summary = answer["weight_breakdown"]
        assert summary["total_weight"] == pytest.approx(total)
        assert sum(r["share"] for r in summary["skills"]) == pytest.approx(1, abs=.0001)
        one = ask(f"{original.role.name}的Python3权重占比是多少？", user_role)["weight_breakdown"]
        assert one["requirement_count"] == len(original.requirements)
        row, = one["skills"]
        assert row["name"] == "Python"
        assert row["weight"] == original.requirements[0].weight
        assert row["share"] == pytest.approx(row["weight"] / total, abs=.00001)
        selected = ask("查看当前岗位的技能权重占比", user_role, original.role.id)
        assert selected["weight_breakdown"] == summary
        leading = ask(f"我想看{original.role.name}哪个技能权重最高", user_role)["weight_breakdown"]
        assert {item["weight"] for item in leading["skills"]} == {max(edge.weight for edge in original.requirements)}
        assert leading["total_weight"] == pytest.approx(total)
    with pytest.raises(HTTPException) as error:
        ask("查询后端工程师的Python和假技能权重", "ROLE_ADMIN")
    assert error.value.status_code == 422
    with pytest.raises(HTTPException) as error:
        ask("查询后端工程师技能权重并改为0.9", "ROLE_ADMIN")
    assert error.value.status_code == 422
    with pytest.raises(HTTPException) as error:
        ask("查询后端工程师技能权重", "ROLE_USER")
    assert error.value.status_code == 403
    assert repo.get(original.graph_id) == original and repo.get(draft.graph_id) == draft


def test_zero_weights_leave_share_undefined_and_recovery_role_name_is_queryable(tmp_path, monkeypatch):
    original = JobKnowledgeGraph.model_validate_json(
        (Path(__file__).resolve().parents[1] / "examples" / "backend_engineer_v1.json").read_text()
    )
    original.role.name = "智能体工作流恢复工程师"
    for edge in original.requirements:
        edge.weight = 0
    repo = FileKnowledgeGraphRepository(tmp_path)
    repo.save(original)
    monkeypatch.setattr(agent, "sync_manager", SimpleNamespace(repository=repo))
    monkeypatch.setattr(agent, "_model_interpret", lambda *_: pytest.fail("This is a read"))
    hr = SimpleNamespace(id="hr", role="ROLE_HR")
    plan = asyncio.run(agent.plan_operation(agent.AgentRequest(text=f"查一下{original.role.name}的Python权重占比"), hr))
    assert plan["token"] is None
    assert plan["weight_breakdown"]["total_weight"] == 0
    assert plan["weight_breakdown"]["skills"][0]["share"] is None
