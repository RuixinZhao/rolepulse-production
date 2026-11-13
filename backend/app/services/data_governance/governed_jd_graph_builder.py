"""Build exact KNOWLEDGE_GRAPH_SCHEMA.md v2.0 documents from governed JDs.

The role registry is an explicit, auditable, schema-shaped normalization
layer.  It supplies the standard role definition, short responsibility names,
normalized skills, levels, weights, and explicit relations.  Governed JD
records supply traceable evidence metadata and verbatim excerpts.  Rule-based
normalization stays in draft status until human review.  Every generated
document is passed through the canonical v2.0 validator before it can be
written.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from datetime import date
import re
from typing import Any, Mapping, Sequence

from app.schemas.data_governance.knowledge_graph import (
    GRAPH_ID_PATTERN,
    JobKnowledgeGraph,
    validate_knowledge_graph,
)


EVIDENCE_ID_PATTERN = re.compile(r"^ev_[0-9]+$")
EVIDENCE_SOURCE_COLLECTIONS = frozenset(
    {"responsibilities", "requirements"}
)
SCHEMA_COLLECTIONS = (
    "responsibilities",
    "skills",
    "requirements",
    "prerequisites",
    "responsibility_skills",
    "related_roles",
)


@dataclass(frozen=True, slots=True)
class GovernedJdGraphBuild:
    """Validated graph documents plus an auditable conversion report."""

    graphs: tuple[JobKnowledgeGraph, ...]
    report: dict[str, Any]


def _required_text(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{field} must not be blank")
    return text


def _record_id(record: Mapping[str, Any]) -> str:
    return _required_text(
        record.get("record_id") or record.get("id"),
        "record_id",
    )


def _observed_date(record: Mapping[str, Any]) -> str:
    published_at = str(record.get("published_at") or "").strip()
    if published_at:
        try:
            return date.fromisoformat(published_at).isoformat()
        except ValueError:
            pass

    parsed = str(record.get("published_at_parsed") or "").strip()
    if parsed:
        try:
            return date.fromisoformat(parsed[:10]).isoformat()
        except ValueError:
            pass
    raise ValueError(f"record {_record_id(record)!r} has no valid published date")


def _confidence(policy: Mapping[str, Any]) -> float:
    value = policy.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("evidence_confidence.value must be numeric")
    confidence = float(value)
    if not 0 <= confidence <= 1:
        raise ValueError("evidence_confidence.value must be between 0 and 1")
    return confidence


def _role_configs(registry: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    roles = registry.get("roles")
    if not isinstance(roles, list) or not roles:
        raise ValueError("role registry must contain a non-empty roles array")

    configs: dict[str, dict[str, Any]] = {}
    graph_ids: set[str] = set()
    role_ids: set[str] = set()
    for index, raw_config in enumerate(roles):
        if not isinstance(raw_config, dict):
            raise ValueError(f"roles[{index}] must be an object")
        config = deepcopy(raw_config)
        source_title = _required_text(
            config.get("source_title"),
            "source_title",
        )
        graph_id = _required_text(config.get("graph_id"), "graph_id")
        if not GRAPH_ID_PATTERN.fullmatch(graph_id):
            raise ValueError(f"invalid graph_id: {graph_id!r}")
        role = config.get("role")
        if not isinstance(role, dict):
            raise ValueError(f"role entry {source_title!r} needs a role object")
        role_id = _required_text(role.get("id"), "role.id")
        if _required_text(role.get("name"), "role.name") != source_title:
            raise ValueError(
                f"role.name must equal source_title for {source_title!r}"
            )
        if graph_id in graph_ids:
            raise ValueError(f"duplicate graph_id: {graph_id!r}")
        if role_id in role_ids:
            raise ValueError(f"duplicate role.id: {role_id!r}")
        graph_ids.add(graph_id)
        role_ids.add(role_id)

        version_meta = config.get("version_meta")
        if not isinstance(version_meta, dict):
            raise ValueError(
                f"role entry {source_title!r} needs version_meta"
            )
        for collection in SCHEMA_COLLECTIONS:
            if not isinstance(config.get(collection), list):
                raise ValueError(
                    f"role entry {source_title!r} needs {collection} array"
                )
        if "emerging_metrics" not in config:
            raise ValueError(
                f"role entry {source_title!r} needs emerging_metrics"
            )

        confidence_policy = config.get("evidence_confidence")
        if not isinstance(confidence_policy, dict):
            raise ValueError(
                f"role entry {source_title!r} needs evidence_confidence"
            )
        _required_text(
            confidence_policy.get("method"),
            "evidence_confidence.method",
        )
        _confidence(confidence_policy)
        _required_text(
            confidence_policy.get("semantics"),
            "evidence_confidence.semantics",
        )
        _required_text(
            confidence_policy.get("basis"),
            "evidence_confidence.basis",
        )
        _required_text(
            confidence_policy.get("review_status"),
            "evidence_confidence.review_status",
        )

        evidence_sources = config.get("evidence_sources")
        if not isinstance(evidence_sources, list) or not evidence_sources:
            raise ValueError(
                f"role entry {source_title!r} needs evidence_sources"
            )
        evidence_ids: set[str] = set()
        for evidence_index, evidence_source in enumerate(evidence_sources):
            if not isinstance(evidence_source, dict):
                raise ValueError(
                    f"evidence_sources[{evidence_index}] must be an object"
                )
            evidence_id = _required_text(
                evidence_source.get("id"),
                "evidence_source.id",
            )
            if not EVIDENCE_ID_PATTERN.fullmatch(evidence_id):
                raise ValueError(f"invalid evidence ID: {evidence_id!r}")
            if evidence_id in evidence_ids:
                raise ValueError(f"duplicate evidence ID: {evidence_id!r}")
            evidence_ids.add(evidence_id)
            collection = _required_text(
                evidence_source.get("source_collection"),
                "evidence_source.source_collection",
            )
            if collection not in EVIDENCE_SOURCE_COLLECTIONS:
                raise ValueError(
                    f"unsupported evidence source collection: {collection!r}"
                )
            excerpt = _required_text(
                evidence_source.get("excerpt"),
                "evidence_source.excerpt",
            )
            if len(excerpt) > 200:
                raise ValueError(
                    f"evidence excerpt exceeds 200 characters: {evidence_id}"
                )
            _required_text(
                evidence_source.get("source_record_id"),
                "evidence_source.source_record_id",
            )

        decisions = config.get("standardization_decisions")
        if not isinstance(decisions, list):
            raise ValueError(
                f"role entry {source_title!r} needs "
                "standardization_decisions array"
            )
        if source_title in configs:
            raise ValueError(
                f"duplicate source_title in registry: {source_title!r}"
            )
        configs[source_title] = config
    return configs


def _duplicate_primaries(
    payload: Mapping[str, Any],
) -> tuple[dict[str, str], dict[str, str]]:
    primary_by_record: dict[str, str] = {}
    group_by_record: dict[str, str] = {}
    groups = payload.get("duplicate_groups", [])
    if not isinstance(groups, list):
        raise ValueError("duplicate_groups must be an array")
    for group in groups:
        if not isinstance(group, dict):
            raise ValueError("every duplicate group must be an object")
        group_id = _required_text(
            group.get("group_id") or group.get("id"),
            "duplicate_group.group_id",
        )
        primary = _required_text(
            group.get("primary_record_id"),
            "duplicate_group.primary_record_id",
        )
        record_ids = group.get("record_ids")
        if not isinstance(record_ids, list):
            raise ValueError("duplicate_group.record_ids must be an array")
        normalized_record_ids = [
            _required_text(value, "duplicate_group.record_id")
            for value in record_ids
        ]
        if primary not in normalized_record_ids:
            raise ValueError(
                f"duplicate group {group_id!r} does not contain its primary record"
            )
        for record_id in normalized_record_ids:
            existing = primary_by_record.setdefault(record_id, primary)
            if existing != primary:
                raise ValueError(
                    f"record {record_id!r} belongs to conflicting duplicate groups"
                )
            group_by_record[record_id] = group_id
    return primary_by_record, group_by_record


def _eligible_records(
    payload: Mapping[str, Any],
    configs: Mapping[str, Mapping[str, Any]],
    quarantined_titles: Mapping[str, Any],
    allowed_compliance_statuses: frozenset[str],
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    raw_records = payload.get("records")
    if not isinstance(raw_records, list):
        raise ValueError("governed dataset must contain a records array")
    if not all(isinstance(record, dict) for record in raw_records):
        raise ValueError("every governed record must be an object")

    primary_by_record, group_by_record = _duplicate_primaries(payload)
    known_record_ids = {_record_id(record) for record in raw_records}
    missing_duplicate_records = sorted(
        set(primary_by_record) - known_record_ids
    )
    if missing_duplicate_records:
        raise ValueError(
            "duplicate groups reference missing records: "
            + ", ".join(missing_duplicate_records)
        )

    accepted: dict[str, list[dict[str, Any]]] = {}
    excluded: list[dict[str, Any]] = []
    for record in sorted(raw_records, key=_record_id):
        record_id = _record_id(record)
        title = str(record.get("normalized_title") or "").strip()
        status = str(record.get("cleaning_status") or "").strip()
        reason: str | None = None
        detail: str | None = None
        if record.get("compliance_status") not in allowed_compliance_statuses:
            reason = "compliance_status_not_allowed"
            detail = str(record.get("compliance_status") or "missing")
        elif record.get("is_latest_version") is not True:
            reason = "latest_version_not_confirmed"
        elif record.get("discard_reason") not in (None, ""):
            reason = "discarded_upstream"
            detail = str(record["discard_reason"])
        elif (
            record_id in primary_by_record
            and primary_by_record[record_id] != record_id
        ):
            reason = "duplicate_non_primary"
            detail = (
                f"{group_by_record[record_id]} primary="
                f"{primary_by_record[record_id]}"
            )
        elif status != "valid":
            reason = f"cleaning_status_{status or 'missing'}"
        elif title not in configs:
            quarantine = quarantined_titles.get(title)
            if isinstance(quarantine, Mapping):
                reason = _required_text(
                    quarantine.get("reason"),
                    "quarantined_title.reason",
                )
                detail = str(quarantine.get("detail") or "").strip() or None
            else:
                reason = "role_not_registered_for_v2"
        if reason is not None:
            item = {
                "record_id": record_id,
                "normalized_title": title or None,
                "reason": reason,
            }
            if detail:
                item["detail"] = detail
            excluded.append(item)
            continue
        accepted.setdefault(title, []).append(record)
    return accepted, excluded


def _evidence_from_source(
    evidence_source: Mapping[str, Any],
    *,
    records_by_id: Mapping[str, Mapping[str, Any]],
    confidence: float,
) -> tuple[dict[str, Any], str, str]:
    evidence_id = str(evidence_source["id"])
    source_record_id = str(evidence_source["source_record_id"])
    record = records_by_id.get(source_record_id)
    if record is None:
        raise ValueError(
            f"{evidence_id} references unavailable record {source_record_id!r}"
        )
    source_collection = str(evidence_source["source_collection"])
    values = record.get(source_collection)
    if not isinstance(values, list) or not all(
        isinstance(value, str) for value in values
    ):
        raise ValueError(
            f"record {source_record_id!r} has invalid {source_collection}"
        )
    excerpt = str(evidence_source["excerpt"])
    if excerpt not in values:
        raise ValueError(
            f"{evidence_id} excerpt is not an exact item in "
            f"{source_collection} of {source_record_id}"
        )

    company_value = record.get("company_name")
    company = str(company_value).strip() if company_value else None
    source_url = _required_text(
        record.get("source_url"),
        f"record {source_record_id!r} source_url",
    )
    evidence = {
        "id": evidence_id,
        "source_type": "jd",
        "source_ref": source_url,
        "company": company,
        "observed_at": _observed_date(record),
        "stance": "support",
        "excerpt": excerpt,
        "confidence": confidence,
    }
    return evidence, source_record_id, source_url


def _source_observations(
    records: Sequence[Mapping[str, Any]],
) -> dict[str, list[Any]]:
    return {
        "education": sorted(
            {
                str(
                    record.get("normalized_education")
                    or record.get("education")
                ).strip()
                for record in records
                if str(
                    record.get("normalized_education")
                    or record.get("education")
                    or ""
                ).strip()
            }
        ),
        "experience_min_years": sorted(
            {
                record["experience_min_years"]
                for record in records
                if record.get("experience_min_years") is not None
            }
        ),
        "experience_max_years": sorted(
            {
                record["experience_max_years"]
                for record in records
                if record.get("experience_max_years") is not None
            }
        ),
        "industries": sorted(
            {
                str(record["industry"]).strip()
                for record in records
                if str(record.get("industry") or "").strip()
            }
        ),
    }


def _build_graph(
    *,
    records: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any],
) -> tuple[JobKnowledgeGraph, dict[str, Any]]:
    records_by_id = {_record_id(record): record for record in records}
    confidence_policy = dict(config["evidence_confidence"])
    confidence = _confidence(confidence_policy)

    evidences: list[dict[str, Any]] = []
    evidence_record_ids: set[str] = set()
    source_urls: dict[str, str] = {}
    for evidence_source in config["evidence_sources"]:
        evidence, source_record_id, source_url = _evidence_from_source(
            evidence_source,
            records_by_id=records_by_id,
            confidence=confidence,
        )
        evidences.append(evidence)
        evidence_record_ids.add(source_record_id)
        source_urls[source_record_id] = source_url

    payload = {
        "schema_version": "2.0",
        "graph_id": deepcopy(config["graph_id"]),
        "version_meta": deepcopy(config["version_meta"]),
        "role": deepcopy(config["role"]),
        "responsibilities": deepcopy(config["responsibilities"]),
        "skills": deepcopy(config["skills"]),
        "requirements": deepcopy(config["requirements"]),
        "prerequisites": deepcopy(config["prerequisites"]),
        "responsibility_skills": deepcopy(
            config["responsibility_skills"]
        ),
        "related_roles": deepcopy(config["related_roles"]),
        "evidences": evidences,
        "emerging_metrics": deepcopy(config["emerging_metrics"]),
    }
    graph, validation = validate_knowledge_graph(payload)
    if graph is None or not validation.is_valid:
        messages = "; ".join(
            f"{issue.path}: {issue.message}" for issue in validation.errors
        )
        raise ValueError(f"generated graph is invalid: {messages}")

    report = {
        "graph_id": graph.graph_id,
        "accepted_record_ids": sorted(records_by_id),
        "evidence_record_ids": sorted(evidence_record_ids),
        "source_urls": source_urls,
        "role_count": 1,
        "responsibility_count": len(graph.responsibilities),
        "skill_count": len(graph.skills),
        "requirement_count": len(graph.requirements),
        "prerequisite_count": len(graph.prerequisites),
        "responsibility_skill_count": len(
            graph.responsibility_skills
        ),
        "related_role_count": len(graph.related_roles),
        "evidence_count": len(graph.evidences),
        "source_observations": _source_observations(records),
        "evidence_confidence": confidence_policy,
        "standardization_decisions": deepcopy(
            config["standardization_decisions"]
        ),
        "validation": validation.to_dict(),
    }
    return graph, report


def build_knowledge_graphs_from_governed_jds(
    payload: Mapping[str, Any],
    registry: Mapping[str, Any],
) -> GovernedJdGraphBuild:
    """Create exact schema-v2 graph documents using reviewed registry data."""

    if not isinstance(payload, Mapping):
        raise ValueError("governed dataset must be a JSON object")
    if not isinstance(registry, Mapping):
        raise ValueError("role registry must be a JSON object")

    configs = _role_configs(registry)
    quarantined_titles = registry.get("quarantined_titles", {})
    if not isinstance(quarantined_titles, Mapping):
        raise ValueError("quarantined_titles must be an object")
    raw_allowed_statuses = registry.get("allowed_compliance_statuses")
    if not isinstance(raw_allowed_statuses, list) or not raw_allowed_statuses:
        raise ValueError(
            "allowed_compliance_statuses must be a non-empty array"
        )
    allowed_compliance_statuses = frozenset(
        _required_text(value, "allowed_compliance_status")
        for value in raw_allowed_statuses
    )
    accepted, excluded = _eligible_records(
        payload,
        configs,
        quarantined_titles,
        allowed_compliance_statuses,
    )

    graphs: list[JobKnowledgeGraph] = []
    graph_reports: list[dict[str, Any]] = []
    for title in sorted(accepted):
        graph, graph_report = _build_graph(
            records=accepted[title],
            config=configs[title],
        )
        graphs.append(graph)
        graph_reports.append(graph_report)

    report = {
        "report_version": "2.0",
        "schema_source": "docs/KNOWLEDGE_GRAPH_SCHEMA.md",
        "dataset_id": payload.get("dataset_id"),
        "source_task_id": payload.get("source_task_id"),
        "input_record_count": len(payload.get("records", [])),
        "generated_graph_count": len(graphs),
        "generated_graphs": graph_reports,
        "excluded_record_count": len(excluded),
        "excluded_records": sorted(
            excluded,
            key=lambda item: str(item["record_id"]),
        ),
        "policies": {
            "schema_priority": (
                "KNOWLEDGE_GRAPH_SCHEMA.md 是唯一最高优先级格式规范"
            ),
            "graph_status": "draft",
            "curation_boundary": (
                "岗位定义、职责短名、技能、等级、权重和关系来自显式标准化"
                "注册表；规则推导内容保持草稿并等待人工复核"
            ),
            "quality_score_usage": (
                "不参与 Evidence.confidence 或其他图谱字段计算"
            ),
            "duplicate_handling": (
                "只保留治理重复组的 primary_record_id"
            ),
            "compliance_gate": sorted(allowed_compliance_statuses),
        },
    }
    return GovernedJdGraphBuild(tuple(graphs), report)


__all__ = [
    "GovernedJdGraphBuild",
    "build_knowledge_graphs_from_governed_jds",
]
