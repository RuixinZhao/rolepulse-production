"""Strict schema and semantic validation for knowledge-graph documents v2.0.

The Pydantic models in this module validate the JSON shape and local field
constraints.  Cross-document references, duplicate relations, cycles, and
quality warnings are evaluated separately so callers receive every semantic
issue in one report instead of failing on the first problem.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
import re
from typing import Annotated, Any, Literal, Mapping, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)


ID_PART = r"[a-z0-9]+(?:_[a-z0-9]+)*"
GRAPH_ID_PATTERN = re.compile(
    rf"^(?P<role_name>{ID_PART})_v(?P<version>[1-9][0-9]*)$"
)


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


def _iso_date(value: str) -> str:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("must be an ISO date in YYYY-MM-DD format")
    try:
        date.fromisoformat(value)
    except ValueError as error:
        raise ValueError("must be a valid ISO date") from error
    return value


NonBlankString = Annotated[str, AfterValidator(_not_blank)]
IsoDateString = Annotated[str, AfterValidator(_iso_date)]
GraphId = Annotated[str, Field(pattern=GRAPH_ID_PATTERN.pattern)]
RoleId = Annotated[str, Field(pattern=rf"^role_{ID_PART}$")]
ResponsibilityId = Annotated[str, Field(pattern=rf"^resp_{ID_PART}$")]
SkillId = Annotated[str, Field(pattern=rf"^skill_{ID_PART}$")]
RequirementId = Annotated[str, Field(pattern=rf"^req_{ID_PART}$")]
PrerequisiteId = Annotated[str, Field(pattern=rf"^pre_{ID_PART}$")]
ResponsibilitySkillId = Annotated[str, Field(pattern=rf"^rs_{ID_PART}$")]
RelatedRoleId = Annotated[str, Field(pattern=rf"^rel_{ID_PART}$")]
EvidenceId = Annotated[str, Field(pattern=r"^ev_[0-9]+$")]

NonNegativeInt = Annotated[int, Field(ge=0)]
PositiveInt = Annotated[int, Field(ge=1)]
SkillLevel = Annotated[int, Field(ge=1, le=4)]
Ratio = Annotated[float, Field(ge=0, le=1)]

SkillCategory = Literal[
    "programming_language",
    "framework",
    "tool",
    "foundation",
    "domain",
    "soft_skill",
]
RequirementType = Literal["required", "optional"]
EducationLevel = Literal["none", "associate", "bachelor", "master", "phd"]
GraphStatus = Literal["draft", "published"]
ChangeType = Literal[
    "added",
    "strengthened",
    "weakened",
    "removed",
    "renamed",
    "migrated",
]
RoleRelationType = Literal["similar_to", "transition_to", "evolved_from"]
EvidenceSourceType = Literal["jd", "report", "interview", "other"]
EvidenceStance = Literal["support", "oppose"]
RoleStage = Literal["emerging", "growing", "mature", "declining"]
IssueSeverity = Literal["error", "warning"]


class StrictGraphModel(BaseModel):
    """Base model shared by every v2.0 graph object."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        validate_default=True,
        allow_inf_nan=False,
    )


class ChangeRecord(StrictGraphModel):
    change_type: ChangeType
    target_skill_id: SkillId
    note: NonBlankString
    evidence_ids: list[EvidenceId]


class VersionMeta(StrictGraphModel):
    content_version: PositiveInt
    based_on: GraphId | None
    status: GraphStatus
    created_at: IsoDateString
    effective_from: IsoDateString | None
    change_summary: list[ChangeRecord]


class RoleNode(StrictGraphModel):
    id: RoleId
    type: Literal["role"]
    name: NonBlankString
    definition: NonBlankString
    experience_years_min: NonNegativeInt | None
    experience_years_max: NonNegativeInt | None
    education_min: EducationLevel | None
    industries: list[NonBlankString]

    @model_validator(mode="after")
    def validate_experience_range(self) -> Self:
        if (
            self.experience_years_min is not None
            and self.experience_years_max is not None
            and self.experience_years_max < self.experience_years_min
        ):
            raise ValueError(
                "experience_years_max must not be less than "
                "experience_years_min"
            )
        return self


class ResponsibilityNode(StrictGraphModel):
    id: ResponsibilityId
    type: Literal["responsibility"]
    name: NonBlankString
    description: NonBlankString
    evidence_ids: list[EvidenceId]


class SkillNode(StrictGraphModel):
    id: SkillId
    type: Literal["skill"]
    name: NonBlankString
    aliases: list[NonBlankString]
    category: SkillCategory


class RequirementEdge(StrictGraphModel):
    id: RequirementId
    role_id: RoleId
    skill_id: SkillId
    required_level: SkillLevel
    requirement_type: RequirementType
    weight: Ratio
    evidence_ids: list[EvidenceId]


class PrerequisiteEdge(StrictGraphModel):
    id: PrerequisiteId
    from_skill_id: SkillId
    to_skill_id: SkillId
    evidence_ids: list[EvidenceId]


class ResponsibilitySkillEdge(StrictGraphModel):
    id: ResponsibilitySkillId
    responsibility_id: ResponsibilityId
    skill_id: SkillId


class RelatedRoleEdge(StrictGraphModel):
    id: RelatedRoleId
    from_role_id: RoleId
    to_role_id: RoleId
    relation_type: RoleRelationType
    similarity: Ratio | None
    note: str
    evidence_ids: list[EvidenceId]


class EvidenceRecord(StrictGraphModel):
    id: EvidenceId
    source_type: EvidenceSourceType
    source_ref: NonBlankString
    company: NonBlankString | None
    observed_at: IsoDateString
    stance: EvidenceStance
    excerpt: Annotated[NonBlankString, Field(max_length=200)]
    confidence: Ratio


class EmergingMetrics(StrictGraphModel):
    first_seen_at: IsoDateString
    growth_rate: float
    independent_company_count: NonNegativeInt
    independent_source_count: NonNegativeInt
    valid_jd_count: NonNegativeInt
    novelty: Ratio
    stage: RoleStage
    confidence: Ratio


@dataclass(frozen=True, slots=True)
class GraphIssue:
    """One machine-readable validation error or non-blocking warning."""

    severity: IssueSeverity
    code: str
    path: str
    message: str
    context: Mapping[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        value: dict[str, Any] = {
            "severity": self.severity,
            "code": self.code,
            "path": self.path,
            "message": self.message,
        }
        if self.context:
            value["context"] = dict(self.context)
        return value


@dataclass(frozen=True, slots=True)
class GraphValidationReport:
    """Complete structural or semantic validation result."""

    issues: tuple[GraphIssue, ...] = ()

    @property
    def errors(self) -> tuple[GraphIssue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == "error")

    @property
    def warnings(self) -> tuple[GraphIssue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == "warning")

    @property
    def is_valid(self) -> bool:
        return not self.errors

    @property
    def valid(self) -> bool:
        """Alias suited to JSON result builders."""

        return self.is_valid

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.is_valid,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "issues": [issue.to_dict() for issue in self.issues],
        }

    def raise_for_errors(self) -> None:
        if self.errors:
            raise KnowledgeGraphValidationError(self)


class KnowledgeGraphValidationError(ValueError):
    """Raised when a caller explicitly requires semantic validity."""

    def __init__(self, report: GraphValidationReport) -> None:
        self.report = report
        super().__init__(
            f"knowledge graph validation failed with {len(report.errors)} error(s)"
        )


class MarketObservation(StrictGraphModel):
    """An observed market signal, distinct from a curated role requirement."""
    candidate_id: NonBlankString
    skill_id: SkillId
    change_kind: Literal["add", "enhance", "decrease"]
    score_before: Ratio
    score_after: Ratio
    confidence: Ratio
    previous_start: IsoDateString
    previous_end: IsoDateString
    current_start: IsoDateString
    current_end: IsoDateString
    algorithm_version: NonBlankString
    evidence_ids: list[EvidenceId]


class JobKnowledgeGraph(StrictGraphModel):
    """A complete single-role knowledge graph using schema version 2.0."""

    schema_version: Literal["2.0"]
    graph_id: GraphId
    version_meta: VersionMeta
    role: RoleNode
    responsibilities: list[ResponsibilityNode]
    skills: list[SkillNode]
    requirements: list[RequirementEdge]
    prerequisites: list[PrerequisiteEdge]
    responsibility_skills: list[ResponsibilitySkillEdge]
    related_roles: list[RelatedRoleEdge]
    evidences: list[EvidenceRecord]
    emerging_metrics: EmergingMetrics | None
    market_observations: list[MarketObservation] = Field(default_factory=list, exclude_if=lambda value: not value)

    @model_validator(mode="after")
    def validate_market_observations(self) -> Self:
        skill_ids = {skill.id for skill in self.skills}
        evidence_ids = {item.id for item in self.evidences}
        seen = set()
        for item in self.market_observations:
            if item.candidate_id in seen or item.skill_id not in skill_ids:
                raise ValueError("market observation has a duplicate candidate or unknown skill")
            if not item.evidence_ids or not set(item.evidence_ids).issubset(evidence_ids):
                raise ValueError("market observation requires existing graph evidence")
            seen.add(item.candidate_id)
        return self

    def validate_semantics(self) -> GraphValidationReport:
        return _validate_semantics(self)


# Explicit alias for consumers that want the schema version in the type name.
JobKnowledgeGraphV2 = JobKnowledgeGraph


def _json_pointer(location: tuple[Any, ...]) -> str:
    if not location:
        return ""
    escaped = [
        str(part).replace("~", "~0").replace("/", "~1") for part in location
    ]
    return "/" + "/".join(escaped)


def _structural_report(error: ValidationError) -> GraphValidationReport:
    issues = tuple(
        GraphIssue(
            severity="error",
            code="KG_STRUCTURE_INVALID",
            path=_json_pointer(tuple(detail["loc"])),
            message=detail["msg"],
            context={"validation_type": detail["type"]},
        )
        for detail in error.errors(include_url=False, include_input=False)
    )
    return GraphValidationReport(issues)


def validate_knowledge_graph(
    payload: Any,
) -> tuple[JobKnowledgeGraph | None, GraphValidationReport]:
    """Validate an untrusted Python payload without stopping at semantic errors."""

    try:
        graph = JobKnowledgeGraph.model_validate(payload)
    except ValidationError as error:
        return None, _structural_report(error)
    return graph, graph.validate_semantics()


def _issue(
    issues: list[GraphIssue],
    severity: IssueSeverity,
    code: str,
    path: str,
    message: str,
    **context: Any,
) -> None:
    issues.append(
        GraphIssue(
            severity=severity,
            code=code,
            path=path,
            message=message,
            context=context or None,
        )
    )


def _report_duplicate_ids(
    issues: list[GraphIssue],
    collection_name: str,
    values: list[Any],
) -> None:
    first_indices: dict[str, int] = {}
    for index, value in enumerate(values):
        first_index = first_indices.setdefault(value.id, index)
        if first_index != index:
            _issue(
                issues,
                "error",
                "KG_DUPLICATE_ID",
                f"/{collection_name}/{index}/id",
                "ID must be unique within its entity type",
                id=value.id,
                first_path=f"/{collection_name}/{first_index}/id",
            )


def _report_duplicate_keys(
    issues: list[GraphIssue],
    collection_name: str,
    values: list[Any],
    fields: tuple[str, ...],
) -> None:
    first_indices: dict[tuple[Any, ...], int] = {}
    for index, value in enumerate(values):
        key = tuple(getattr(value, field) for field in fields)
        first_index = first_indices.setdefault(key, index)
        if first_index != index:
            _issue(
                issues,
                "error",
                "KG_DUPLICATE_RELATION",
                f"/{collection_name}/{index}",
                "relation endpoint combination must be unique",
                fields=fields,
                values=key,
                first_path=f"/{collection_name}/{first_index}",
            )


def _report_evidence_references(
    issues: list[GraphIssue],
    collection_name: str,
    values: list[Any],
    evidence_ids: set[str],
) -> None:
    for index, value in enumerate(values):
        for evidence_index, evidence_id in enumerate(value.evidence_ids):
            if evidence_id not in evidence_ids:
                _issue(
                    issues,
                    "error",
                    "KG_EVIDENCE_REF_NOT_FOUND",
                    (
                        f"/{collection_name}/{index}/evidence_ids/"
                        f"{evidence_index}"
                    ),
                    "referenced evidence does not exist in this document",
                    evidence_id=evidence_id,
                )


def _canonical_suffix(value: str, prefix: str) -> str:
    return value[len(prefix) :]


def _report_canonical_id(
    issues: list[GraphIssue],
    path: str,
    actual: str,
    expected: str,
) -> None:
    if actual != expected:
        _issue(
            issues,
            "error",
            "KG_NON_CANONICAL_RELATION_ID",
            path,
            "relation ID does not match its referenced endpoints",
            actual=actual,
            expected=expected,
        )


def _find_cycle(
    component: set[str],
    adjacency: Mapping[str, set[str]],
) -> list[str]:
    visited: set[str] = set()
    active: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        visited.add(node)
        active[node] = len(stack)
        stack.append(node)
        for target in sorted(adjacency.get(node, ())):
            if target not in component:
                continue
            if target in active:
                return stack[active[target] :] + [target]
            if target not in visited:
                cycle = visit(target)
                if cycle:
                    return cycle
        stack.pop()
        active.pop(node, None)
        return None

    for node in sorted(component):
        if node not in visited:
            cycle = visit(node)
            if cycle:
                return cycle
    return sorted(component)


def _cyclic_components(
    skill_ids: set[str],
    adjacency: Mapping[str, set[str]],
) -> list[set[str]]:
    next_index = 0
    indices: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[set[str]] = []

    def connect(node: str) -> None:
        nonlocal next_index
        indices[node] = next_index
        lowlinks[node] = next_index
        next_index += 1
        stack.append(node)
        on_stack.add(node)

        for target in sorted(adjacency.get(node, ())):
            if target not in indices:
                connect(target)
                lowlinks[node] = min(lowlinks[node], lowlinks[target])
            elif target in on_stack:
                lowlinks[node] = min(lowlinks[node], indices[target])

        if lowlinks[node] != indices[node]:
            return
        component: set[str] = set()
        while stack:
            member = stack.pop()
            on_stack.remove(member)
            component.add(member)
            if member == node:
                break
        if len(component) > 1:
            components.append(component)

    for skill_id in sorted(skill_ids):
        if skill_id not in indices:
            connect(skill_id)
    return components


def _validate_semantics(graph: JobKnowledgeGraph) -> GraphValidationReport:
    issues: list[GraphIssue] = []
    graph_match = GRAPH_ID_PATTERN.fullmatch(graph.graph_id)
    assert graph_match is not None  # guaranteed by structural validation
    role_name = graph_match.group("role_name")
    graph_version = int(graph_match.group("version"))

    if graph_version != graph.version_meta.content_version:
        _issue(
            issues,
            "error",
            "KG_CONTENT_VERSION_MISMATCH",
            "/version_meta/content_version",
            "content_version must match the graph_id version suffix",
            graph_id=graph.graph_id,
            content_version=graph.version_meta.content_version,
        )

    expected_role_id = f"role_{role_name}"
    if graph.role.id != expected_role_id:
        _issue(
            issues,
            "error",
            "KG_GRAPH_ROLE_MISMATCH",
            "/role/id",
            "role.id must match the role name encoded in graph_id",
            actual=graph.role.id,
            expected=expected_role_id,
        )

    if graph_version == 1:
        if graph.version_meta.based_on is not None:
            _issue(
                issues,
                "error",
                "KG_FIRST_VERSION_BASED_ON",
                "/version_meta/based_on",
                "the first content version must have based_on set to null",
            )
        if graph.version_meta.change_summary:
            _issue(
                issues,
                "error",
                "KG_FIRST_VERSION_CHANGE_SUMMARY",
                "/version_meta/change_summary",
                "the first content version must have an empty change_summary",
            )
    else:
        expected_based_on = f"{role_name}_v{graph_version - 1}"
        if graph.version_meta.based_on != expected_based_on:
            _issue(
                issues,
                "error",
                "KG_PREVIOUS_VERSION_MISMATCH",
                "/version_meta/based_on",
                "based_on must identify the immediately preceding content version",
                actual=graph.version_meta.based_on,
                expected=expected_based_on,
            )

    collections = {
        "responsibilities": graph.responsibilities,
        "skills": graph.skills,
        "requirements": graph.requirements,
        "prerequisites": graph.prerequisites,
        "responsibility_skills": graph.responsibility_skills,
        "related_roles": graph.related_roles,
        "evidences": graph.evidences,
    }
    for collection_name, values in collections.items():
        _report_duplicate_ids(issues, collection_name, values)

    _report_duplicate_keys(
        issues,
        "requirements",
        graph.requirements,
        ("role_id", "skill_id"),
    )
    _report_duplicate_keys(
        issues,
        "prerequisites",
        graph.prerequisites,
        ("from_skill_id", "to_skill_id"),
    )
    _report_duplicate_keys(
        issues,
        "responsibility_skills",
        graph.responsibility_skills,
        ("responsibility_id", "skill_id"),
    )
    _report_duplicate_keys(
        issues,
        "related_roles",
        graph.related_roles,
        ("from_role_id", "to_role_id", "relation_type"),
    )

    skill_ids = {skill.id for skill in graph.skills}
    responsibility_ids = {
        responsibility.id for responsibility in graph.responsibilities
    }
    evidence_ids = {evidence.id for evidence in graph.evidences}

    _report_evidence_references(
        issues,
        "version_meta/change_summary",
        graph.version_meta.change_summary,
        evidence_ids,
    )
    _report_evidence_references(
        issues,
        "responsibilities",
        graph.responsibilities,
        evidence_ids,
    )
    _report_evidence_references(
        issues,
        "requirements",
        graph.requirements,
        evidence_ids,
    )
    _report_evidence_references(
        issues,
        "prerequisites",
        graph.prerequisites,
        evidence_ids,
    )
    _report_evidence_references(
        issues,
        "related_roles",
        graph.related_roles,
        evidence_ids,
    )

    for index, requirement in enumerate(graph.requirements):
        if requirement.role_id != graph.role.id:
            _issue(
                issues,
                "error",
                "KG_ROLE_REF_MISMATCH",
                f"/requirements/{index}/role_id",
                "requirements.role_id must equal the top-level role.id",
                actual=requirement.role_id,
                expected=graph.role.id,
            )
        if requirement.skill_id not in skill_ids:
            _issue(
                issues,
                "error",
                "KG_SKILL_REF_NOT_FOUND",
                f"/requirements/{index}/skill_id",
                "referenced skill does not exist in this document",
                skill_id=requirement.skill_id,
            )
        expected_id = (
            "req_"
            f"{_canonical_suffix(requirement.role_id, 'role_')}_"
            f"{_canonical_suffix(requirement.skill_id, 'skill_')}"
        )
        _report_canonical_id(
            issues,
            f"/requirements/{index}/id",
            requirement.id,
            expected_id,
        )

    adjacency: dict[str, set[str]] = defaultdict(set)
    accepted_pairs: set[tuple[str, str]] = set()
    for index, prerequisite in enumerate(graph.prerequisites):
        for field_name in ("from_skill_id", "to_skill_id"):
            skill_id = getattr(prerequisite, field_name)
            if skill_id not in skill_ids:
                _issue(
                    issues,
                    "error",
                    "KG_SKILL_REF_NOT_FOUND",
                    f"/prerequisites/{index}/{field_name}",
                    "referenced skill does not exist in this document",
                    skill_id=skill_id,
                )
        if prerequisite.from_skill_id == prerequisite.to_skill_id:
            _issue(
                issues,
                "error",
                "KG_PREREQUISITE_SELF_LOOP",
                f"/prerequisites/{index}",
                "a skill cannot be its own prerequisite",
                skill_id=prerequisite.from_skill_id,
            )
        expected_id = (
            "pre_"
            f"{_canonical_suffix(prerequisite.from_skill_id, 'skill_')}_"
            f"{_canonical_suffix(prerequisite.to_skill_id, 'skill_')}"
        )
        _report_canonical_id(
            issues,
            f"/prerequisites/{index}/id",
            prerequisite.id,
            expected_id,
        )
        pair = (prerequisite.from_skill_id, prerequisite.to_skill_id)
        if (
            pair not in accepted_pairs
            and pair[0] != pair[1]
            and pair[0] in skill_ids
            and pair[1] in skill_ids
        ):
            accepted_pairs.add(pair)
            adjacency[pair[0]].add(pair[1])

    for index, relation in enumerate(graph.responsibility_skills):
        if relation.responsibility_id not in responsibility_ids:
            _issue(
                issues,
                "error",
                "KG_RESPONSIBILITY_REF_NOT_FOUND",
                f"/responsibility_skills/{index}/responsibility_id",
                "referenced responsibility does not exist in this document",
                responsibility_id=relation.responsibility_id,
            )
        if relation.skill_id not in skill_ids:
            _issue(
                issues,
                "error",
                "KG_SKILL_REF_NOT_FOUND",
                f"/responsibility_skills/{index}/skill_id",
                "referenced skill does not exist in this document",
                skill_id=relation.skill_id,
            )
        expected_id = (
            "rs_"
            f"{_canonical_suffix(relation.responsibility_id, 'resp_')}_"
            f"{_canonical_suffix(relation.skill_id, 'skill_')}"
        )
        _report_canonical_id(
            issues,
            f"/responsibility_skills/{index}/id",
            relation.id,
            expected_id,
        )

    for index, relation in enumerate(graph.related_roles):
        if relation.from_role_id != graph.role.id:
            _issue(
                issues,
                "error",
                "KG_ROLE_REF_MISMATCH",
                f"/related_roles/{index}/from_role_id",
                "related_roles.from_role_id must equal the top-level role.id",
                actual=relation.from_role_id,
                expected=graph.role.id,
            )
        expected_id = (
            "rel_"
            f"{_canonical_suffix(relation.from_role_id, 'role_')}_"
            f"{_canonical_suffix(relation.to_role_id, 'role_')}"
        )
        _report_canonical_id(
            issues,
            f"/related_roles/{index}/id",
            relation.id,
            expected_id,
        )

    for component in _cyclic_components(skill_ids, adjacency):
        edge_ids = [
            prerequisite.id
            for prerequisite in graph.prerequisites
            if prerequisite.from_skill_id in component
            and prerequisite.to_skill_id in component
        ]
        _issue(
            issues,
            "error",
            "KG_PREREQUISITE_CYCLE",
            "/prerequisites",
            "prerequisite relations must form a directed acyclic graph",
            cycle=_find_cycle(component, adjacency),
            edge_ids=edge_ids,
        )

    for index, requirement in enumerate(graph.requirements):
        if (
            requirement.requirement_type == "required"
            and not requirement.evidence_ids
        ):
            _issue(
                issues,
                "warning",
                "KGW_REQUIRED_WITHOUT_EVIDENCE",
                f"/requirements/{index}/evidence_ids",
                "a required skill has no supporting evidence",
                requirement_id=requirement.id,
            )

    referenced_skills = {
        requirement.skill_id for requirement in graph.requirements
    }
    referenced_skills.update(
        prerequisite.from_skill_id for prerequisite in graph.prerequisites
    )
    referenced_skills.update(
        prerequisite.to_skill_id for prerequisite in graph.prerequisites
    )
    referenced_skills.update(
        relation.skill_id for relation in graph.responsibility_skills
    )
    for index, skill in enumerate(graph.skills):
        if skill.id not in referenced_skills:
            _issue(
                issues,
                "warning",
                "KGW_ORPHAN_SKILL",
                f"/skills/{index}",
                "skill is not used by any requirement or relation",
                skill_id=skill.id,
            )

    referenced_evidence: set[str] = set()
    evidence_owners = [
        *graph.version_meta.change_summary,
        *graph.responsibilities,
        *graph.requirements,
        *graph.prerequisites,
        *graph.related_roles,
    ]
    for owner in evidence_owners:
        referenced_evidence.update(owner.evidence_ids)
    for index, evidence in enumerate(graph.evidences):
        if evidence.id not in referenced_evidence:
            _issue(
                issues,
                "warning",
                "KGW_UNREFERENCED_EVIDENCE",
                f"/evidences/{index}",
                "evidence is not referenced by any graph conclusion",
                evidence_id=evidence.id,
            )

    linked_responsibilities = {
        relation.responsibility_id for relation in graph.responsibility_skills
    }
    for index, responsibility in enumerate(graph.responsibilities):
        if responsibility.id not in linked_responsibilities:
            _issue(
                issues,
                "warning",
                "KGW_RESPONSIBILITY_WITHOUT_SKILL",
                f"/responsibilities/{index}",
                "responsibility has no associated skill",
                responsibility_id=responsibility.id,
            )

    if (
        graph.emerging_metrics is not None
        and graph.emerging_metrics.stage in {"emerging", "growing"}
        and graph.version_meta.status == "published"
    ):
        _issue(
            issues,
            "warning",
            "KGW_PUBLISHED_EMERGING_ROLE",
            "/emerging_metrics/stage",
            "an emerging or growing role is already marked as published",
            stage=graph.emerging_metrics.stage,
        )

    return GraphValidationReport(tuple(issues))


__all__ = [
    "ChangeRecord",
    "EmergingMetrics",
    "EvidenceRecord",
    "GraphIssue",
    "GraphValidationReport",
    "JobKnowledgeGraph",
    "JobKnowledgeGraphV2",
    "KnowledgeGraphValidationError",
    "PrerequisiteEdge",
    "RelatedRoleEdge",
    "RequirementEdge",
    "ResponsibilityNode",
    "ResponsibilitySkillEdge",
    "RoleNode",
    "SkillNode",
    "VersionMeta",
    "validate_knowledge_graph",
]
