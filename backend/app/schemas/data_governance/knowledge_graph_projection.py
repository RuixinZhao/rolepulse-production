"""Read-only graph projections backed by the local v2.0 document index.

These models are deliberately presentation-only.  The canonical stored object
remains ``JobKnowledgeGraph`` and is persisted byte-for-byte as validated v2.0
JSON in the local index.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _ProjectionModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


GraphProjectionNodeKind = Literal["role", "responsibility", "skill"]
GraphProjectionEdgeKind = Literal[
    "role_responsibility",
    "requirement",
    "prerequisite",
    "responsibility_skill",
    "related_role",
]


class KnowledgeGraphProjectionNode(_ProjectionModel):
    id: str
    label: str
    kind: GraphProjectionNodeKind
    graph_ids: list[str]
    source_ids: list[str]
    external: bool = False
    properties: dict[str, Any] = Field(default_factory=dict)


class KnowledgeGraphProjectionEdge(_ProjectionModel):
    id: str
    source: str
    target: str
    kind: GraphProjectionEdgeKind
    graph_ids: list[str]
    evidence_ids: list[str]
    properties: dict[str, Any] = Field(default_factory=dict)


class KnowledgeGraphProjection(_ProjectionModel):
    nodes: list[KnowledgeGraphProjectionNode]
    edges: list[KnowledgeGraphProjectionEdge]
    focus_node_id: str | None
    depth: int = Field(ge=0, le=2)
    source_graph_count: int = Field(ge=0)
    generated_from: Literal["local_sqlite_v2_index"] = "local_sqlite_v2_index"


class KnowledgeGraphSearchMatch(_ProjectionModel):
    node_id: str
    label: str
    kind: GraphProjectionNodeKind
    graph_ids: list[str]
    source_ids: list[str]
    source_ids_by_graph: dict[str, list[str]] = Field(default_factory=dict)
    meta: str


class KnowledgeGraphSearchResult(_ProjectionModel):
    query: str
    depth: int = Field(ge=0, le=2)
    matches: list[KnowledgeGraphSearchMatch]
    graph: KnowledgeGraphProjection | None


__all__ = [
    "KnowledgeGraphProjection",
    "KnowledgeGraphProjectionEdge",
    "KnowledgeGraphProjectionNode",
    "KnowledgeGraphSearchMatch",
    "KnowledgeGraphSearchResult",
]
