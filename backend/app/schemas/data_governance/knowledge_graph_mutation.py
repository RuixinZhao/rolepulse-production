"""Validated requests and responses for versioned graph-node mutations."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.data_governance.knowledge_graph import (
    EducationLevel,
    GRAPH_ID_PATTERN,
    JobKnowledgeGraph,
    SkillCategory,
)


class _MutationModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KnowledgeGraphNodeUpdate(_MutationModel):
    """Editable fields across the three canonical v2.0 node kinds."""

    name: str | None = Field(default=None, max_length=120)
    definition: str | None = Field(default=None, max_length=2000)
    description: str | None = Field(default=None, max_length=2000)
    aliases: list[str] | None = None
    category: SkillCategory | None = None
    experience_years_min: int | None = Field(default=None, ge=0)
    experience_years_max: int | None = Field(default=None, ge=0)
    education_min: EducationLevel | None = None
    industries: list[str] | None = None

    @field_validator("name", "definition", "description")
    @classmethod
    def validate_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("字段不能为空")
        return normalized

    @field_validator("aliases", "industries")
    @classmethod
    def normalize_string_list(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        result: list[str] = []
        for item in value:
            normalized = item.strip()
            if not normalized:
                raise ValueError("列表项不能为空")
            if normalized not in result:
                result.append(normalized)
        return result

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("至少提交一个需要修改的字段")
        return self


class KnowledgeGraphMutationResult(_MutationModel):
    action: Literal["updated", "deleted"]
    previous_graph_id: str
    graph_id: str
    content_version: int
    node_id: str
    node_kind: Literal["role", "responsibility", "skill"]
    node_name: str
    affected_relation_count: int = Field(ge=0)
    warnings: list[str]
    graph: JobKnowledgeGraph


class KnowledgeGraphRollbackRequest(_MutationModel):
    target_graph_id: str = Field(pattern=GRAPH_ID_PATTERN.pattern)


class KnowledgeGraphRollbackResult(_MutationModel):
    action: Literal["rolled_back"] = "rolled_back"
    previous_graph_id: str
    target_graph_id: str
    graph_id: str
    content_version: int
    warnings: list[str]
    graph: JobKnowledgeGraph


__all__ = [
    "KnowledgeGraphMutationResult",
    "KnowledgeGraphNodeUpdate",
    "KnowledgeGraphRollbackRequest",
    "KnowledgeGraphRollbackResult",
]
