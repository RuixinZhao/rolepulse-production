"""Create immutable schema-v2 graph versions for manual node edits/deletes."""

from __future__ import annotations

import unicodedata
import hashlib
from copy import deepcopy
from datetime import date
from typing import Any, Literal

from app.repositories.data_governance.file_knowledge_graph import (
    FileKnowledgeGraphRepository,
)
from app.schemas.data_governance.knowledge_graph import (
    GRAPH_ID_PATTERN,
    JobKnowledgeGraph,
)
from app.schemas.data_governance.knowledge_graph_mutation import (
    KnowledgeGraphMutationResult,
    KnowledgeGraphNodeUpdate,
    KnowledgeGraphRollbackResult,
)


NodeKind = Literal["role", "responsibility", "skill"]


def _normalized_node_name(value: str) -> str:
    """Match the normalization used by the local graph projection."""

    return " ".join(
        unicodedata.normalize("NFKC", value).strip().lower().split()
    )


class KnowledgeGraphMutationNotFoundError(LookupError):
    """The requested graph version or canonical node does not exist."""


class KnowledgeGraphMutationConflictError(ValueError):
    """The mutation conflicts with immutable-version rules."""


class KnowledgeGraphMutationService:
    """Apply manual changes by appending a validated draft graph version."""

    _ROLE_FIELDS = {
        "name",
        "definition",
        "experience_years_min",
        "experience_years_max",
        "education_min",
        "industries",
    }
    _RESPONSIBILITY_FIELDS = {"name", "description"}
    _SKILL_FIELDS = {"name", "aliases", "category"}

    def __init__(self, repository: FileKnowledgeGraphRepository) -> None:
        self._repository = repository

    def _load_latest(self, graph_id: str) -> JobKnowledgeGraph:
        if GRAPH_ID_PATTERN.fullmatch(graph_id) is None:
            raise KnowledgeGraphMutationNotFoundError(
                f"知识图谱 {graph_id} 不存在"
            )
        graph = self._repository.get(graph_id)
        if graph is None:
            raise KnowledgeGraphMutationNotFoundError(
                f"知识图谱 {graph_id} 不存在"
            )
        latest = next(
            (
                item
                for item in self._repository.latest()
                if item.role.id == graph.role.id
            ),
            None,
        )
        if latest is None or latest.graph_id != graph.graph_id:
            latest_id = latest.graph_id if latest is not None else "未知"
            raise KnowledgeGraphMutationConflictError(
                f"只能修改岗位的最新版本；当前最新版本为 {latest_id}"
            )
        return graph

    @staticmethod
    def _next_payload(
        previous: JobKnowledgeGraph,
        change_summary: list[dict[str, Any]],
        *,
        content_source: JobKnowledgeGraph | None = None,
    ) -> dict[str, Any]:
        match = GRAPH_ID_PATTERN.fullmatch(previous.graph_id)
        if match is None:
            raise KnowledgeGraphMutationConflictError(
                f"图谱编号 {previous.graph_id} 不符合 v2.0 规则"
            )
        version = previous.version_meta.content_version + 1
        role_name = match.group("role_name")
        payload = deepcopy((content_source or previous).model_dump(mode="json"))
        payload["graph_id"] = f"{role_name}_v{version}"
        payload["version_meta"] = {
            "content_version": version,
            "based_on": previous.graph_id,
            "status": "draft",
            "created_at": date.today().isoformat(),
            "effective_from": None,
            "change_summary": change_summary,
        }
        return payload

    def versions(self, graph_id: str) -> tuple[JobKnowledgeGraph, ...]:
        if GRAPH_ID_PATTERN.fullmatch(graph_id) is None:
            raise KnowledgeGraphMutationNotFoundError(
                f"知识图谱 {graph_id} 不存在"
            )
        graph = self._repository.get(graph_id)
        if graph is None:
            raise KnowledgeGraphMutationNotFoundError(
                f"知识图谱 {graph_id} 不存在"
            )
        return self._repository.versions_for_role(graph.role.id)

    @staticmethod
    def _rollback_changes(
        current: JobKnowledgeGraph,
        target: JobKnowledgeGraph,
    ) -> list[dict[str, Any]]:
        current_skills = {item.id: item for item in current.skills}
        target_skills = {item.id: item for item in target.skills}
        changes: list[dict[str, Any]] = []
        for skill_id, skill in target_skills.items():
            current_skill = current_skills.get(skill_id)
            if current_skill is None:
                change_type = "added"
                note = f"版本回退恢复技能“{skill.name}”"
            elif current_skill.name != skill.name:
                change_type = "renamed"
                note = (
                    f"版本回退将技能名称由“{current_skill.name}”恢复为"
                    f"“{skill.name}”"
                )
            else:
                continue
            evidence_ids = list(dict.fromkeys(
                evidence_id
                for requirement in target.requirements
                if requirement.skill_id == skill_id
                for evidence_id in requirement.evidence_ids
            ))
            changes.append({
                "change_type": change_type,
                "target_skill_id": skill_id,
                "note": note,
                "evidence_ids": evidence_ids,
            })
        for skill_id, skill in current_skills.items():
            if skill_id not in target_skills:
                changes.append({
                    "change_type": "removed",
                    "target_skill_id": skill_id,
                    "note": f"版本回退移除后续版本新增的技能“{skill.name}”",
                    "evidence_ids": [],
                })
        return changes

    def rollback(
        self,
        graph_id: str,
        target_graph_id: str,
    ) -> KnowledgeGraphRollbackResult:
        current = self._load_latest(graph_id)
        if GRAPH_ID_PATTERN.fullmatch(target_graph_id) is None:
            raise KnowledgeGraphMutationNotFoundError(
                f"回退目标版本 {target_graph_id} 不存在"
            )
        target = self._repository.get(target_graph_id)
        if target is None:
            raise KnowledgeGraphMutationNotFoundError(
                f"回退目标版本 {target_graph_id} 不存在"
            )
        if target.role.id != current.role.id:
            raise KnowledgeGraphMutationConflictError(
                "只能回退到同一个岗位的历史版本"
            )
        if target.graph_id == current.graph_id:
            raise KnowledgeGraphMutationConflictError("当前已经是所选版本")
        payload = self._next_payload(
            current,
            self._rollback_changes(current, target),
            content_source=target,
        )
        graph = JobKnowledgeGraph.model_validate(payload)
        report = graph.validate_semantics()
        report.raise_for_errors()
        try:
            self._repository.save(graph)
        except FileExistsError as error:
            raise KnowledgeGraphMutationConflictError(str(error)) from error
        return KnowledgeGraphRollbackResult(
            previous_graph_id=current.graph_id,
            target_graph_id=target.graph_id,
            graph_id=graph.graph_id,
            content_version=graph.version_meta.content_version,
            warnings=[
                f"{issue.code}: {issue.message}" for issue in report.warnings
            ],
            graph=graph,
        )

    @staticmethod
    def _find_node(
        payload: dict[str, Any],
        node_id: str,
    ) -> tuple[NodeKind, dict[str, Any]]:
        role = payload["role"]
        if role["id"] == node_id:
            return "role", role
        for responsibility in payload["responsibilities"]:
            if responsibility["id"] == node_id:
                return "responsibility", responsibility
        for skill in payload["skills"]:
            if skill["id"] == node_id:
                return "skill", skill
        raise KnowledgeGraphMutationNotFoundError(
            f"节点 {node_id} 不存在于该图谱版本"
        )

    def _save_result(
        self,
        *,
        previous: JobKnowledgeGraph,
        payload: dict[str, Any],
        action: Literal["updated", "deleted"],
        node_id: str,
        node_kind: NodeKind,
        node_name: str,
        affected_relation_count: int,
    ) -> KnowledgeGraphMutationResult:
        graph = JobKnowledgeGraph.model_validate(payload)
        report = graph.validate_semantics()
        report.raise_for_errors()
        try:
            self._repository.save(graph)
        except FileExistsError as error:
            raise KnowledgeGraphMutationConflictError(str(error)) from error
        return KnowledgeGraphMutationResult(
            action=action,
            previous_graph_id=previous.graph_id,
            graph_id=graph.graph_id,
            content_version=graph.version_meta.content_version,
            node_id=node_id,
            node_kind=node_kind,
            node_name=node_name,
            affected_relation_count=affected_relation_count,
            warnings=[
                f"{issue.code}: {issue.message}" for issue in report.warnings
            ],
            graph=graph,
        )

    def update_node(
        self,
        graph_id: str,
        node_id: str,
        update: KnowledgeGraphNodeUpdate,
    ) -> KnowledgeGraphMutationResult:
        previous = self._load_latest(graph_id)
        payload = self._next_payload(previous, [])
        node_kind, node = self._find_node(payload, node_id)
        values = update.model_dump(exclude_unset=True)
        allowed = {
            "role": self._ROLE_FIELDS,
            "responsibility": self._RESPONSIBILITY_FIELDS,
            "skill": self._SKILL_FIELDS,
        }[node_kind]
        unsupported = set(values) - allowed
        if unsupported:
            fields = "、".join(sorted(unsupported))
            raise KnowledgeGraphMutationConflictError(
                f"{node_kind} 节点不支持修改字段：{fields}"
            )
        previous_values = {key: node.get(key) for key in values}
        if all(previous_values[key] == value for key, value in values.items()):
            raise KnowledgeGraphMutationConflictError("提交内容没有实际变化")

        old_name = str(node["name"])
        if node_kind == "skill" and "name" in values:
            normalized_name = _normalized_node_name(str(values["name"]))
            duplicate = next(
                (
                    skill
                    for skill in payload["skills"]
                    if skill["id"] != node_id
                    and _normalized_node_name(str(skill["name"]))
                    == normalized_name
                ),
                None,
            )
            if duplicate is not None:
                raise KnowledgeGraphMutationConflictError(
                    f"技能名称“{values['name']}”与已有技能“{duplicate['name']}”重复"
                )
        node.update(values)
        if node_kind == "skill" and node.get("name") != old_name:
            evidence_ids = list(dict.fromkeys(
                evidence_id
                for requirement in payload["requirements"]
                if requirement["skill_id"] == node_id
                for evidence_id in requirement["evidence_ids"]
            ))
            payload["version_meta"]["change_summary"] = [{
                "change_type": "renamed",
                "target_skill_id": node_id,
                "note": f"技能名称由“{old_name}”修改为“{node['name']}”",
                "evidence_ids": evidence_ids,
            }]

        return self._save_result(
            previous=previous,
            payload=payload,
            action="updated",
            node_id=node_id,
            node_kind=node_kind,
            node_name=str(node["name"]),
            affected_relation_count=0,
        )

    def add_skill(self, graph_id: str, name: str, category: str = "domain") -> KnowledgeGraphMutationResult:
        """Append a role-skill requirement as an unverified draft version."""
        previous = self._load_latest(graph_id)
        name = name.strip()
        if not name or len(name) > 120:
            raise KnowledgeGraphMutationConflictError("技能名称必须为 1 到 120 个字符")
        if any(_normalized_node_name(name) in {
            _normalized_node_name(skill.name),
            *(_normalized_node_name(alias) for alias in skill.aliases),
        } for skill in previous.skills):
            raise KnowledgeGraphMutationConflictError(f"技能“{name}”已存在于该岗位图谱")
        suffix = hashlib.sha256(_normalized_node_name(name).encode("utf-8")).hexdigest()[:16]
        skill_id = f"skill_{suffix}"
        if any(skill.id == skill_id for skill in previous.skills):
            raise KnowledgeGraphMutationConflictError("技能编号冲突，请调整技能名称")
        payload = self._next_payload(previous, [{
            "change_type": "added", "target_skill_id": skill_id,
            "note": f"人工提出新增技能“{name}”，待补充证据并审核",
            "evidence_ids": [],
        }])
        payload["skills"].append({"id": skill_id, "type": "skill", "name": name, "aliases": [], "category": category})
        payload["requirements"].append({
            "id": f"req_{previous.role.id.removeprefix('role_')}_{suffix}",
            "role_id": previous.role.id, "skill_id": skill_id,
            "required_level": 2, "requirement_type": "optional", "weight": 0.5,
            "evidence_ids": [],
        })
        return self._save_result(previous=previous, payload=payload, action="updated",
                                 node_id=skill_id, node_kind="skill", node_name=name,
                                 affected_relation_count=1)

    def add_responsibility(self, graph_id: str, name: str, description: str) -> KnowledgeGraphMutationResult:
        previous = self._load_latest(graph_id)
        name, description = name.strip(), description.strip()
        if not name or len(name) > 120 or not description or len(description) > 2000:
            raise KnowledgeGraphMutationConflictError("职责名称和说明不能为空")
        if any(_normalized_node_name(item.name) == _normalized_node_name(name) for item in previous.responsibilities):
            raise KnowledgeGraphMutationConflictError(f"职责“{name}”已存在")
        suffix = hashlib.sha256(_normalized_node_name(name).encode()).hexdigest()[:16]
        node_id = f"resp_{suffix}"
        payload = self._next_payload(previous, [])
        payload["responsibilities"].append({"id": node_id, "type": "responsibility", "name": name, "description": description, "evidence_ids": []})
        return self._save_result(previous=previous, payload=payload, action="updated", node_id=node_id,
                                 node_kind="responsibility", node_name=name, affected_relation_count=0)

    def update_requirement(self, graph_id: str, skill_id: str, changes: dict[str, Any]) -> KnowledgeGraphMutationResult:
        previous = self._load_latest(graph_id)
        payload = self._next_payload(previous, [])
        skill = next((item for item in payload["skills"] if item["id"] == skill_id), None)
        requirement = next((item for item in payload["requirements"] if item["skill_id"] == skill_id), None)
        if skill is None or requirement is None:
            raise KnowledgeGraphMutationNotFoundError("该岗位没有找到对应技能要求")
        allowed = {"weight", "required_level", "requirement_type"}
        if not changes or set(changes) - allowed:
            raise KnowledgeGraphMutationConflictError("不支持的技能要求修改")
        old = dict(requirement)
        requirement.update(changes)
        if old == requirement:
            raise KnowledgeGraphMutationConflictError("提交内容没有实际变化")
        # Validate types before comparing; no model-provided evidence is invented.
        JobKnowledgeGraph.model_validate(payload)
        before = (old["weight"], old["required_level"], int(old["requirement_type"] == "required"))
        after = (requirement["weight"], requirement["required_level"], int(requirement["requirement_type"] == "required"))
        summary = []
        for kind, condition in (("strengthened", any(a > b for a, b in zip(after, before))),
                                ("weakened", any(a < b for a, b in zip(after, before)))):
            if condition:
                summary.append({"change_type": kind, "target_skill_id": skill_id,
                                "note": f"人工调整技能“{skill['name']}”的岗位要求",
                                "evidence_ids": list(requirement["evidence_ids"])})
        payload["version_meta"]["change_summary"] = summary
        return self._save_result(previous=previous, payload=payload, action="updated", node_id=skill_id,
                                 node_kind="skill", node_name=skill["name"], affected_relation_count=1)

    def delete_node(
        self,
        graph_id: str,
        node_id: str,
    ) -> KnowledgeGraphMutationResult:
        previous = self._load_latest(graph_id)
        payload = self._next_payload(previous, [])
        node_kind, node = self._find_node(payload, node_id)
        node_name = str(node["name"])
        affected_relation_count = 0

        if node_kind == "role":
            raise KnowledgeGraphMutationConflictError(
                "岗位节点不可直接删除；请编辑岗位信息，或删除具体职责和技能节点"
            )
        elif node_kind == "responsibility":
            before = len(payload["responsibility_skills"])
            payload["responsibility_skills"] = [
                relation
                for relation in payload["responsibility_skills"]
                if relation["responsibility_id"] != node_id
            ]
            affected_relation_count = (
                before - len(payload["responsibility_skills"]) + 1
            )
            payload["responsibilities"] = [
                item
                for item in payload["responsibilities"]
                if item["id"] != node_id
            ]
        else:
            removed_requirements = [
                item
                for item in payload["requirements"]
                if item["skill_id"] == node_id
            ]
            removed_prerequisites = [
                item
                for item in payload["prerequisites"]
                if node_id in (item["from_skill_id"], item["to_skill_id"])
            ]
            removed_responsibility_skills = [
                item
                for item in payload["responsibility_skills"]
                if item["skill_id"] == node_id
            ]
            affected_relation_count = (
                len(removed_requirements)
                + len(removed_prerequisites)
                + len(removed_responsibility_skills)
            )
            evidence_ids = list(dict.fromkeys(
                evidence_id
                for relation in [*removed_requirements, *removed_prerequisites]
                for evidence_id in relation["evidence_ids"]
            ))
            payload["version_meta"]["change_summary"] = [{
                "change_type": "removed",
                "target_skill_id": node_id,
                "note": f"从岗位图谱移除技能“{node_name}”及其关联关系",
                "evidence_ids": evidence_ids,
            }]
            payload["skills"] = [
                item for item in payload["skills"] if item["id"] != node_id
            ]
            payload["requirements"] = [
                item for item in payload["requirements"]
                if item["skill_id"] != node_id
            ]
            payload["prerequisites"] = [
                item for item in payload["prerequisites"]
                if node_id not in (item["from_skill_id"], item["to_skill_id"])
            ]
            payload["responsibility_skills"] = [
                item for item in payload["responsibility_skills"]
                if item["skill_id"] != node_id
            ]

        return self._save_result(
            previous=previous,
            payload=payload,
            action="deleted",
            node_id=node_id,
            node_kind=node_kind,
            node_name=node_name,
            affected_relation_count=affected_relation_count,
        )


__all__ = [
    "KnowledgeGraphMutationConflictError",
    "KnowledgeGraphMutationNotFoundError",
    "KnowledgeGraphMutationService",
]
