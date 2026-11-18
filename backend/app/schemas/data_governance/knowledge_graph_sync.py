"""API models for listing and manually synchronizing role graphs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KnowledgeGraphSummary(_ApiModel):
    graph_id: str
    role_id: str
    role_name: str
    status: Literal["draft", "published"]
    content_version: int
    created_at: str
    responsibility_count: int
    skill_count: int
    evidence_count: int


class KnowledgeGraphList(_ApiModel):
    items: list[KnowledgeGraphSummary]
    total: int


class KnowledgeGraphCatalog(KnowledgeGraphList):
    """Visible graph catalog plus complete version and role totals."""

    version_total: int = Field(ge=0)
    role_total: int = Field(ge=0)
    visible_total: int = Field(ge=0)


GraphSyncStatus = Literal[
    "queued",
    "running",
    "succeeded",
    "partial",
    "failed",
]


class KnowledgeGraphSyncTask(_ApiModel):
    task_id: str
    source: Literal["postgresql", "file"] = "file"
    status: GraphSyncStatus
    progress: int = Field(ge=0, le=100)
    message: str
    current_role: str | None
    input_record_count: int
    candidate_role_count: int
    generated_count: int
    unchanged_count: int
    skipped_count: int | None = None
    compared_unchanged_count: int | None = None
    force_rebuild: bool = False
    excluded_record_count: int
    graph_ids: list[str]
    role_errors: dict[str, str]
    created_at: str
    finished_at: str | None


__all__ = [
    "KnowledgeGraphCatalog",
    "KnowledgeGraphList",
    "KnowledgeGraphSummary",
    "KnowledgeGraphSyncTask",
]
