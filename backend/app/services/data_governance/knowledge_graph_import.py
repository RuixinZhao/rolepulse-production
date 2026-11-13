"""Validate and prepare schema-v2 job knowledge graphs for persistence."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any, Protocol

from pydantic import BaseModel

from app.domain.job_knowledge_graph import (
    KnowledgeGraphWriteResult,
    PreparedJobKnowledgeGraph,
)
from app.schemas.data_governance.knowledge_graph import JobKnowledgeGraph


class KnowledgeGraphRepository(Protocol):
    """Persistence boundary for a complete, immutable graph version."""

    def store_graph(
        self,
        graph: PreparedJobKnowledgeGraph,
    ) -> KnowledgeGraphWriteResult: ...


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def _snapshot_key(graph_id: str, entity_id: str) -> str:
    return f"{graph_id}:{entity_id}"


def _entity_row(graph_id: str, properties: Mapping[str, Any]) -> dict[str, Any]:
    row = dict(properties)
    row["graph_id"] = graph_id
    row["key"] = _snapshot_key(graph_id, str(properties["id"]))
    return row


def _warning_message(warning: Any) -> str:
    message = getattr(warning, "message", None)
    return str(message if message is not None else warning)


def _validate_input(
    value: JobKnowledgeGraph | Mapping[str, Any] | BaseModel,
) -> tuple[JobKnowledgeGraph, tuple[str, ...]]:
    if isinstance(value, JobKnowledgeGraph):
        graph = value
    elif isinstance(value, BaseModel):
        graph = JobKnowledgeGraph.model_validate(value.model_dump())
    else:
        graph = JobKnowledgeGraph.model_validate(value)

    report = graph.validate_semantics()
    report.raise_for_errors()
    return graph, tuple(_warning_message(item) for item in report.warnings)


def prepare_knowledge_graph(
    value: JobKnowledgeGraph | Mapping[str, Any] | BaseModel,
) -> PreparedJobKnowledgeGraph:
    """Return a canonical, validated and version-scoped graph projection."""

    graph, warnings = _validate_input(value)
    payload = graph.model_dump(mode="json")
    payload_json = _canonical_json(payload)
    content_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
    graph_id = graph.graph_id
    version_meta = payload["version_meta"]

    graph_properties = {
        "graph_id": graph_id,
        "schema_version": payload["schema_version"],
        "content_hash": content_hash,
        "payload_json": payload_json,
        "content_version": version_meta["content_version"],
        "based_on": version_meta["based_on"],
        "status": version_meta["status"],
        "created_at": version_meta["created_at"],
        "effective_from": version_meta["effective_from"],
        "change_summary_json": _canonical_json(version_meta["change_summary"]),
        "emerging_metrics_json": _canonical_json(payload["emerging_metrics"]),
    }

    role = _entity_row(graph_id, payload["role"])
    responsibilities = tuple(
        _entity_row(graph_id, item) for item in payload["responsibilities"]
    )
    skills = tuple(_entity_row(graph_id, item) for item in payload["skills"])
    evidences = tuple(
        _entity_row(graph_id, item) for item in payload["evidences"]
    )

    requirements = tuple(
        {
            **item,
            "graph_id": graph_id,
            "key": _snapshot_key(graph_id, item["id"]),
            "role_key": _snapshot_key(graph_id, item["role_id"]),
            "skill_key": _snapshot_key(graph_id, item["skill_id"]),
        }
        for item in payload["requirements"]
    )
    prerequisites = tuple(
        {
            **item,
            "graph_id": graph_id,
            "key": _snapshot_key(graph_id, item["id"]),
            "from_skill_key": _snapshot_key(graph_id, item["from_skill_id"]),
            "to_skill_key": _snapshot_key(graph_id, item["to_skill_id"]),
        }
        for item in payload["prerequisites"]
    )
    responsibility_skills = tuple(
        {
            **item,
            "graph_id": graph_id,
            "key": _snapshot_key(graph_id, item["id"]),
            "responsibility_key": _snapshot_key(
                graph_id,
                item["responsibility_id"],
            ),
            "skill_key": _snapshot_key(graph_id, item["skill_id"]),
        }
        for item in payload["responsibility_skills"]
    )
    related_roles = tuple(
        {
            **item,
            "graph_id": graph_id,
            "key": _snapshot_key(graph_id, item["id"]),
            "from_role_key": _snapshot_key(graph_id, item["from_role_id"]),
        }
        for item in payload["related_roles"]
    )

    return PreparedJobKnowledgeGraph(
        graph_id=graph_id,
        content_hash=content_hash,
        payload_json=payload_json,
        graph_properties=graph_properties,
        role=role,
        responsibilities=responsibilities,
        skills=skills,
        evidences=evidences,
        requirements=requirements,
        prerequisites=prerequisites,
        responsibility_skills=responsibility_skills,
        related_roles=related_roles,
        warnings=warnings,
    )


class KnowledgeGraphImportService:
    """Import one complete schema-v2 graph without adding inferred content."""

    def __init__(self, repository: KnowledgeGraphRepository) -> None:
        self._repository = repository

    def import_graph(
        self,
        value: JobKnowledgeGraph | Mapping[str, Any] | BaseModel,
    ) -> KnowledgeGraphWriteResult:
        return self._repository.store_graph(prepare_knowledge_graph(value))
