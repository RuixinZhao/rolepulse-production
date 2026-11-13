"""Validated editing of the latest role graph draft."""
from __future__ import annotations

import hashlib
import re
from threading import RLock
from typing import Any

from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph
from app.services.data_governance.knowledge_graph_mutation import (
    KnowledgeGraphMutationConflictError, KnowledgeGraphMutationNotFoundError,
    KnowledgeGraphMutationService,
)

COLLECTIONS = {
    "responsibilities": "responsibilities", "skills": "skills", "evidences": "evidences",
    "requirements": "requirements", "prerequisites": "prerequisites",
    "responsibility-skills": "responsibility_skills", "related-roles": "related_roles",
}
_LOCK = RLock()


class GraphGovernanceService:
    def __init__(self, repository: FileKnowledgeGraphRepository) -> None:
        self.repository = repository
        self.mutations = KnowledgeGraphMutationService(repository)

    def _latest(self, graph_id: str, *, draft: bool = False) -> JobKnowledgeGraph:
        graph = self.mutations._load_latest(graph_id)
        if draft and graph.version_meta.status != "draft":
            raise KnowledgeGraphMutationConflictError("已发布图谱不可修改，请先创建草稿")
        return graph

    def create_draft(self, graph_id: str) -> JobKnowledgeGraph:
        with _LOCK:
            graph = self._latest(graph_id)
            if graph.version_meta.status == "draft":
                return graph
            draft = JobKnowledgeGraph.model_validate(self.mutations._next_payload(graph, []))
            draft.validate_semantics().raise_for_errors()
            self.repository.save(draft)
            return draft

    def delete_draft(self, graph_id: str) -> None:
        with _LOCK:
            graph = self._latest(graph_id, draft=True)
            if not graph.version_meta.based_on or not self.repository.get(graph.version_meta.based_on):
                raise KnowledgeGraphMutationConflictError("草稿的上一版本不存在，无法安全删除；请先恢复历史版本")
            self.repository.delete_draft(graph_id)

    def update_role(self, graph_id: str, values: dict[str, Any]) -> JobKnowledgeGraph:
        allowed = {"name", "definition", "experience_years_min", "experience_years_max", "education_min", "industries"}
        if set(values) - allowed:
            raise KnowledgeGraphMutationConflictError("包含不可修改的岗位字段")
        with _LOCK:
            graph = self._latest(graph_id, draft=True)
            payload = graph.model_dump(mode="json")
            payload["role"].update(values)
            updated = JobKnowledgeGraph.model_validate(payload)
            updated.validate_semantics().raise_for_errors()
            self.repository.replace_draft(updated)
            return updated

    @staticmethod
    def _field(collection: str) -> str:
        if collection not in COLLECTIONS:
            raise KnowledgeGraphMutationNotFoundError("不支持的图谱集合")
        return COLLECTIONS[collection]

    def _refresh_skill_changes(self, graph: JobKnowledgeGraph, payload: dict[str, Any], skill_ids: set[str]) -> None:
        """Recalculate touched skill changes against the actual parent version."""
        if not skill_ids or not graph.version_meta.based_on:
            return
        parent = self.repository.get(graph.version_meta.based_on)
        if parent is None:
            raise KnowledgeGraphMutationConflictError("上一版本不存在，无法更新技能变化记录")
        before_skills = {item.id: item for item in parent.skills}
        after_skills = {item["id"]: item for item in payload["skills"]}
        before_req = {item.skill_id: item for item in parent.requirements}
        after_req = {item["skill_id"]: item for item in payload["requirements"]}
        valid_evidence = {item["id"] for item in payload["evidences"]}
        changes = [item for item in payload["version_meta"]["change_summary"] if item["target_skill_id"] not in skill_ids]
        for skill_id in sorted(skill_ids):
            old, new = before_skills.get(skill_id), after_skills.get(skill_id)
            old_req, new_req = before_req.get(skill_id), after_req.get(skill_id)
            name = new["name"] if new else old.name if old else skill_id
            evidence = list(dict.fromkeys((new_req or {}).get("evidence_ids", []) if new_req else (old_req.evidence_ids if old_req else [])))
            evidence = [item for item in evidence if item in valid_evidence]
            kinds: list[str] = []
            if old is None and new is not None or old_req is None and new_req is not None:
                kinds.append("added")
            elif old is not None and new is None or old_req is not None and new_req is None:
                kinds.append("removed")
            else:
                if old and new and old.name != new["name"]:
                    kinds.append("renamed")
                if old_req and new_req:
                    old_values = (old_req.required_level, old_req.weight, int(old_req.requirement_type == "required"))
                    new_values = (new_req["required_level"], new_req["weight"], int(new_req["requirement_type"] == "required"))
                    if any(a > b for a, b in zip(new_values, old_values)):
                        kinds.append("strengthened")
                    if any(a < b for a, b in zip(new_values, old_values)):
                        kinds.append("weakened")
            for kind in kinds:
                changes.append({"change_type": kind, "target_skill_id": skill_id,
                                "note": f"图谱治理：技能“{name}”{ {'added': '新增', 'removed': '移除', 'renamed': '更名', 'strengthened': '要求增强', 'weakened': '要求减弱'}[kind] }",
                                "evidence_ids": evidence})
        payload["version_meta"]["change_summary"] = changes

    @staticmethod
    def _prepare(collection: str, item: dict[str, Any], graph: JobKnowledgeGraph, *, creating: bool) -> dict[str, Any]:
        result = dict(item)
        if collection in {"skills", "responsibilities"}:
            prefix = "skill" if collection == "skills" else "resp"
            if creating and not result.get("id"):
                name = str(result.get("name") or "").strip()
                if not name:
                    raise KnowledgeGraphMutationConflictError("名称不能为空")
                normalized = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
                digest = hashlib.sha256(name.encode()).hexdigest()[:12]
                suffix = f"{normalized}_{digest}" if normalized and not name.isascii() else normalized or digest
                result["id"] = f"{prefix}_{suffix}"
            result["type"] = "skill" if collection == "skills" else "responsibility"
            if collection == "skills":
                result.setdefault("aliases", [])
            else:
                result.setdefault("evidence_ids", [])
        elif collection == "evidences" and creating and not result.get("id"):
            used = {int(item.id[3:]) for item in graph.evidences}
            result["id"] = f"ev_{max(used, default=0) + 1:06d}"
        elif collection in {"requirements", "prerequisites", "responsibility-skills", "related-roles"}:
            if collection == "requirements":
                result["role_id"] = graph.role.id
                parts = ("req", graph.role.id.removeprefix("role_"), str(result.get("skill_id", "")).removeprefix("skill_"))
            elif collection == "prerequisites":
                parts = ("pre", str(result.get("from_skill_id", "")).removeprefix("skill_"), str(result.get("to_skill_id", "")).removeprefix("skill_"))
            elif collection == "responsibility-skills":
                parts = ("rs", str(result.get("responsibility_id", "")).removeprefix("resp_"), str(result.get("skill_id", "")).removeprefix("skill_"))
            else:
                result["from_role_id"] = graph.role.id
                parts = ("rel", graph.role.id.removeprefix("role_"), str(result.get("to_role_id", "")).removeprefix("role_"))
            expected = "_".join(parts)
            if result.get("id") and result["id"] != expected:
                raise KnowledgeGraphMutationConflictError(f"关系 ID 应为 {expected}")
            result["id"] = expected
        return result

    def write_item(self, graph_id: str, collection: str, values: dict[str, Any], item_id: str | None = None) -> JobKnowledgeGraph:
        with _LOCK:
            graph = self._latest(graph_id, draft=True)
            field = self._field(collection)
            payload = graph.model_dump(mode="json")
            items = payload[field]
            affected_skills: set[str] = set()
            if item_id is None:
                prepared = self._prepare(collection, values, graph, creating=True)
                items.append(prepared)
            else:
                index = next((i for i, item in enumerate(items) if item["id"] == item_id), None)
                if index is None:
                    raise KnowledgeGraphMutationNotFoundError("条目不存在")
                if values.get("id", item_id) != item_id:
                    raise KnowledgeGraphMutationConflictError("不能修改已有条目的 ID")
                merged = {**items[index], **values}
                if collection == "requirements":
                    affected_skills.add(items[index]["skill_id"])
                if collection in {"requirements", "prerequisites", "responsibility-skills", "related-roles"}:
                    merged.pop("id", None)
                prepared = self._prepare(collection, merged, graph, creating=False)
                items[index] = prepared
            if collection == "skills":
                affected_skills.add(prepared["id"])
            elif collection == "requirements":
                affected_skills.add(prepared["skill_id"])
            JobKnowledgeGraph.model_validate(payload)
            self._refresh_skill_changes(graph, payload, affected_skills)
            updated = JobKnowledgeGraph.model_validate(payload)
            updated.validate_semantics().raise_for_errors()
            self.repository.replace_draft(updated)
            return updated

    def delete_item(self, graph_id: str, collection: str, item_id: str) -> JobKnowledgeGraph:
        with _LOCK:
            graph = self._latest(graph_id, draft=True)
            field = self._field(collection)
            payload = graph.model_dump(mode="json")
            if not any(item["id"] == item_id for item in payload[field]):
                raise KnowledgeGraphMutationNotFoundError("条目不存在")
            affected_skills = {item_id} if collection == "skills" else {
                item["skill_id"] for item in payload[field] if collection == "requirements" and item["id"] == item_id
            }
            if collection == "evidences":
                owners = [*payload["responsibilities"], *payload["requirements"], *payload["prerequisites"], *payload["related_roles"], *payload["version_meta"]["change_summary"]]
                if any(item_id in item.get("evidence_ids", []) for item in owners):
                    raise KnowledgeGraphMutationConflictError("证据仍被图谱引用，请先移除相关引用")
            if collection == "skills":
                payload["requirements"] = [item for item in payload["requirements"] if item["skill_id"] != item_id]
                payload["prerequisites"] = [item for item in payload["prerequisites"] if item_id not in (item["from_skill_id"], item["to_skill_id"])]
                payload["responsibility_skills"] = [item for item in payload["responsibility_skills"] if item["skill_id"] != item_id]
            if collection == "responsibilities":
                payload["responsibility_skills"] = [item for item in payload["responsibility_skills"] if item["responsibility_id"] != item_id]
            payload[field] = [item for item in payload[field] if item["id"] != item_id]
            self._refresh_skill_changes(graph, payload, affected_skills)
            updated = JobKnowledgeGraph.model_validate(payload)
            updated.validate_semantics().raise_for_errors()
            self.repository.replace_draft(updated)
            return updated
