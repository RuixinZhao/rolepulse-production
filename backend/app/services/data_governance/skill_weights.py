"""Read verified graph weights and publish an expert's versioned, evidence-backed edits."""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy.orm import Session

from app.repositories.data_governance.file_knowledge_graph import FileKnowledgeGraphRepository
from app.schemas.data_governance.knowledge_graph import EvidenceId, GraphId, JobKnowledgeGraph, SkillId
from app.services.data_governance.job_catalog_publisher import JobCatalogPublishError, publish_graph_to_job_catalog
from app.services.data_governance.knowledge_graph_mutation import KnowledgeGraphMutationService


class WeightChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    skill_id: SkillId
    weight: Annotated[float, Field(ge=0, le=1)]
    evidence_ids: Annotated[list[EvidenceId], Field(min_length=1, max_length=100)]

    @model_validator(mode="after")
    def unique_evidences(self):
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("同一条证据只需选择一次")
        return self


class WeightPublication(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    expected_graph_id: GraphId
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    changes: Annotated[list[WeightChange], Field(min_length=1, max_length=50)]

    @model_validator(mode="after")
    def unique_skills(self):
        if len({item.skill_id for item in self.changes}) != len(self.changes):
            raise ValueError("每项技能只能提交一次")
        return self


class WeightConflict(ValueError):
    """A newer version or unfinished expert draft prevents this publication."""


@lru_cache(maxsize=2048)
def _public_entry(path: Path, identity: tuple[int, int, int, int]) -> tuple[str, str, str, int, bool] | None:
    # Cache immutable metadata only. A replaced, republished, or edited file gets a new identity.
    graph = FileKnowledgeGraphRepository(path.parent).get(path.stem)
    if graph is None or graph.version_meta.status != "published":
        return None
    return graph.role.id, graph.role.name, graph.graph_id, graph.version_meta.content_version, bool(graph.requirements)


def published_role_summaries(repository: FileKnowledgeGraphRepository) -> list[dict]:
    by_role = {}
    for path in repository.root.glob("*.json"):
        try:
            stat = path.stat()
        except FileNotFoundError:
            continue
        entry = _public_entry(path, (stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size))
        if entry and (entry[0] not in by_role or entry[3] > by_role[entry[0]][3]):
            by_role[entry[0]] = entry
    return [
        {"role_id": role_id, "role_name": name, "graph_id": graph_id, "version": version}
        for role_id, name, graph_id, version, visible in sorted(by_role.values(), key=lambda row: (row[1], row[0]))
        if visible
    ]


def published_for_role(repository: FileKnowledgeGraphRepository, role_id: str) -> JobKnowledgeGraph:
    return _published(repository.versions_for_role(role_id))


def _published(versions: tuple[JobKnowledgeGraph, ...]) -> JobKnowledgeGraph:
    for graph in versions:
        if graph.version_meta.status == "published":
            return graph
    raise LookupError("未找到该岗位的已发布图谱")


def weight_snapshot(graph: JobKnowledgeGraph, *, has_pending_draft: bool = False) -> dict:
    total = math.fsum(edge.weight for edge in graph.requirements)
    names = {skill.id: skill.name for skill in graph.skills}
    skills = [{
        "skill_id": edge.skill_id, "name": names[edge.skill_id], "weight": edge.weight,
        "share": edge.weight / total if total else None,
        "required_level": edge.required_level, "requirement_type": edge.requirement_type,
        "evidence_ids": list(edge.evidence_ids),
    } for edge in graph.requirements]
    skills.sort(key=lambda s: (-s["weight"], s["name"], s["skill_id"]))
    return {
        "role_id": graph.role.id, "role_name": graph.role.name, "graph_id": graph.graph_id,
        "version": graph.version_meta.content_version, "effective_from": graph.version_meta.effective_from,
        "total_weight": total, "has_pending_draft": has_pending_draft, "skills": skills,
    }


def current_weights(repository: FileKnowledgeGraphRepository, role_id: str) -> dict:
    versions = repository.versions_for_role(role_id)
    graph = _published(versions)
    return weight_snapshot(graph, has_pending_draft=versions[0].graph_id != graph.graph_id)


def skill_history(repository: FileKnowledgeGraphRepository, role_id: str, skill_id: str) -> dict:
    points = []
    for graph in reversed(repository.versions_for_role(role_id)):
        if graph.version_meta.status != "published":
            continue
        requirement = next((edge for edge in graph.requirements if edge.skill_id == skill_id), None)
        if not requirement and not points:
            continue
        audit = repository.publication_record(graph)
        total = math.fsum(edge.weight for edge in graph.requirements)
        change = next((c for c in graph.version_meta.change_summary if c.target_skill_id == skill_id), None)
        points.append({
            "version": graph.version_meta.content_version, "graph_id": graph.graph_id,
            "effective_from": graph.version_meta.effective_from, "published_at": audit.get("published_at"),
            "weight": requirement.weight if requirement else None,
            "share": requirement.weight / total if requirement and total else None,
            "reason": change.note if change else None,
            "evidence_ids": list(change.evidence_ids if change else requirement.evidence_ids if requirement else []),
        })
    if not points:
        raise LookupError("该岗位没有这项技能的已发布要求")
    return {"skill_id": skill_id, "points": points}


def _prepare_graph(current: JobKnowledgeGraph, edit: WeightPublication) -> JobKnowledgeGraph:
    payload = KnowledgeGraphMutationService._next_payload(current, [])
    requirements = {edge["skill_id"]: edge for edge in payload["requirements"]}
    for item in edit.changes:
        row = requirements.get(item.skill_id)
        if row is None:
            raise ValueError("只能修改此岗位已存在的技能要求")
        if not set(item.evidence_ids).issubset(row["evidence_ids"]):
            raise ValueError("所选证据必须关联到此岗位的这项技能要求")
        previous = row["weight"]
        if item.weight == previous:
            raise ValueError("请输入与当前权重不同的新值")
        row["weight"] = item.weight
        payload["version_meta"]["change_summary"].append({
            "change_type": "strengthened" if item.weight > previous else "weakened",
            "target_skill_id": item.skill_id, "note": edit.reason, "evidence_ids": item.evidence_ids,
        })
    if not any(row["weight"] > 0 for row in requirements.values()):
        raise ValueError("岗位至少需要一项非零技能权重")
    payload["version_meta"]["status"] = "published"
    payload["version_meta"]["effective_from"] = payload["version_meta"]["created_at"]
    updated = JobKnowledgeGraph.model_validate(payload)
    updated.validate_semantics().raise_for_errors()
    return updated


def _request_key(edit: WeightPublication, actor: str) -> str:
    # Form order and evidence selection order do not change the requested publication.
    data = edit.model_dump()
    data["actor"] = actor
    data["changes"].sort(key=lambda row: row["skill_id"])
    for change in data["changes"]:
        change["evidence_ids"].sort()
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _finish_intent(repository: FileKnowledgeGraphRepository, session: Session, intent: dict) -> JobKnowledgeGraph:
    updated = JobKnowledgeGraph.model_validate(intent["graph"])
    path = repository.weight_intent_path(updated.role.id)
    existing = repository.get(updated.graph_id)
    if existing is not None and existing != updated:
        raise WeightConflict("待发布版本与已有图谱内容冲突，请检查发布记录")
    if existing is None:
        # A disk/DB failure can postpone this operation until a later day.
        # The official requirement takes effect on publication, not on the failed attempt.
        today = datetime.now(timezone.utc).date().isoformat()
        if updated.version_meta.effective_from != today:
            updated.version_meta.effective_from = today
            intent["graph"] = updated.model_dump(mode="json")
            repository.write_json(path, intent)
        try:
            publish_graph_to_job_catalog(session, updated)
        except JobCatalogPublishError:
            # The publisher rolled back a definite constraint/validation failure.
            path.unlink(missing_ok=True)
            raise
        repository.save(updated, publication={
            "actor": intent["actor"], "reason": intent["reason"], "request_key": intent["request_key"],
        })
    path.unlink(missing_ok=True)
    return updated


def publish_weights(repository: FileKnowledgeGraphRepository, session: Session, role_id: str,
                    edit: WeightPublication, actor: str) -> JobKnowledgeGraph:
    """Persist intent before the idempotent DB projection; recover interrupted work on retry."""
    key = _request_key(edit, actor)
    with repository.write_lock():
        versions = repository.versions_for_role(role_id)
        current = _published(versions)
        pending = repository.weight_intent_path(role_id)
        if pending.is_file():
            intent = json.loads(pending.read_text(encoding="utf-8"))
            completed = _finish_intent(repository, session, intent)
            if intent["request_key"] == key:
                return completed
            versions = repository.versions_for_role(role_id)
            current = _published(versions)
        if current.graph_id != edit.expected_graph_id:
            if repository.publication_record(current).get("request_key") == key:
                return current
            raise WeightConflict("已发布版本已变化，请刷新后重新核对权重")
        if versions[0].graph_id != current.graph_id:
            raise WeightConflict("当前岗位有待处理草稿，请在图谱治理中处理后再发布权重")
        updated = _prepare_graph(current, edit)
        intent = {"request_key": key, "actor": actor, "reason": edit.reason, "graph": updated.model_dump(mode="json")}
        repository.write_json(pending, intent)
        return _finish_intent(repository, session, intent)
