"""Domain objects for importing schema-v2 job knowledge graphs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


class KnowledgeGraphConflictError(RuntimeError):
    """Raised when one graph id is reused for different graph content."""


@dataclass(frozen=True)
class PreparedJobKnowledgeGraph:
    """A validated, lossless graph document prepared for Neo4j projection."""

    graph_id: str
    content_hash: str
    payload_json: str
    graph_properties: dict[str, Any]
    role: dict[str, Any]
    responsibilities: tuple[dict[str, Any], ...]
    skills: tuple[dict[str, Any], ...]
    evidences: tuple[dict[str, Any], ...]
    requirements: tuple[dict[str, Any], ...]
    prerequisites: tuple[dict[str, Any], ...]
    responsibility_skills: tuple[dict[str, Any], ...]
    related_roles: tuple[dict[str, Any], ...]
    warnings: tuple[str, ...] = ()

    @property
    def content_version(self) -> int:
        return int(self.graph_properties["content_version"])

    @property
    def role_count(self) -> int:
        return 1

    @property
    def responsibility_count(self) -> int:
        return len(self.responsibilities)

    @property
    def skill_count(self) -> int:
        return len(self.skills)

    @property
    def evidence_count(self) -> int:
        return len(self.evidences)

    @property
    def requirement_count(self) -> int:
        return len(self.requirements)

    @property
    def prerequisite_count(self) -> int:
        return len(self.prerequisites)

    @property
    def responsibility_skill_count(self) -> int:
        return len(self.responsibility_skills)

    @property
    def related_role_count(self) -> int:
        return len(self.related_roles)


@dataclass(frozen=True)
class KnowledgeGraphWriteResult:
    """Summary of one committed schema-v2 graph import."""

    graph_id: str
    content_hash: str
    content_version: int
    role_count: int
    responsibility_count: int
    skill_count: int
    evidence_count: int
    requirement_count: int
    prerequisite_count: int
    responsibility_skill_count: int
    related_role_count: int
    committed_at: datetime
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "graph_id": self.graph_id,
            "content_hash": self.content_hash,
            "content_version": self.content_version,
            "role_count": self.role_count,
            "responsibility_count": self.responsibility_count,
            "skill_count": self.skill_count,
            "evidence_count": self.evidence_count,
            "requirement_count": self.requirement_count,
            "prerequisite_count": self.prerequisite_count,
            "responsibility_skill_count": self.responsibility_skill_count,
            "related_role_count": self.related_role_count,
            "committed_at": self.committed_at.isoformat(),
            "warnings": list(self.warnings),
        }
