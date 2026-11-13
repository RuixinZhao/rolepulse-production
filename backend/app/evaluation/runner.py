from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from typing import Any, Iterable

from app.evaluation.dataset import BenchmarkDataset, DatasetValidationError
from app.evaluation.metrics import (
    Counts,
    bootstrap_interval,
    classification_metrics,
    clustered_accuracy_interval,
    derive_match_label,
    match_responsibilities,
    mean,
    scalar_counts,
    set_counts,
)
from app.evaluation.normalize import (
    SkillResolver,
    level_number,
    normalize_key,
    normalize_text,
    normalize_title,
    token_overlap,
)


TRACK_FILES = {
    "jd": ("jd_predictions.jsonl", "jd_id"),
    "resume": ("resume_predictions.jsonl", "resume_id"),
    "matching": ("matching_predictions.jsonl", "case_id"),
}


@dataclass(frozen=True)
class EvaluationConfig:
    split: str
    high_threshold: float = 75.0
    low_threshold: float = 55.0
    bootstrap_iterations: int = 1000
    seed: int = 20260826

    def __post_init__(self) -> None:
        if (
            isinstance(self.high_threshold, bool)
            or isinstance(self.low_threshold, bool)
            or not math.isfinite(self.high_threshold)
            or not math.isfinite(self.low_threshold)
            or self.low_threshold >= self.high_threshold
        ):
            raise ValueError("Evaluation thresholds must be finite and low < high")
        if self.bootstrap_iterations < 0:
            raise ValueError("bootstrap_iterations must be non-negative")


def _load_jsonl(path: Path, key: str) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    values: dict[str, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise DatasetValidationError(
                    f"Invalid prediction JSONL {path}:{line_number}: {error}"
                ) from error
            if not isinstance(record, dict):
                raise DatasetValidationError(
                    f"Prediction must be an object: {path}:{line_number}"
                )
            identifier = str(record.get(key) or "")
            if not identifier:
                raise DatasetValidationError(
                    f"Prediction is missing {key}: {path}:{line_number}"
                )
            if identifier in values:
                raise DatasetValidationError(f"Duplicate prediction {key}: {identifier}")
            values[identifier] = record
    return values


def load_prediction_directory(
    directory: str | Path,
    tracks: Iterable[str],
) -> dict[str, dict[str, dict[str, Any]]]:
    root = Path(directory).expanduser().resolve()
    result = {}
    for track in tracks:
        filename, key = TRACK_FILES[track]
        result[track] = _load_jsonl(root / filename, key)
    return result


def _prediction_payload(record: dict[str, Any] | None) -> dict[str, Any]:
    if not record or record.get("error"):
        return {}
    payload = record.get("prediction", record)
    return payload if isinstance(payload, dict) else {}


def _counts_f1(counts: Counts) -> float:
    return float(counts.to_dict()["f1"])


def _bootstrap_counts(
    counts: list[Counts],
    config: EvaluationConfig,
) -> list[float] | None:
    def statistic(sample: list[Counts]) -> float:
        total = Counts()
        for item in sample:
            total.add(item)
        return _counts_f1(total)

    return bootstrap_interval(
        counts,
        statistic,
        iterations=config.bootstrap_iterations,
        seed=config.seed,
    )


def _skill_items(payload: dict[str, Any]) -> list[tuple[Any, str | None, dict[str, Any]]]:
    items: list[tuple[Any, str | None, dict[str, Any]]] = []
    raw_skills = payload.get("skills")
    if isinstance(raw_skills, list):
        for raw in raw_skills:
            item = raw if isinstance(raw, dict) else {"name": raw}
            requirement = normalize_text(
                item.get("requirement_type")
                or item.get("requirement")
                or item.get("type")
                or ""
            )
            if requirement in {"must", "mandatory", "必备", "必须", "核心"}:
                requirement = "required"
            elif requirement in {
                "bonus",
                "preferred",
                "preference",
                "nice_to_have",
                "加分",
                "可选",
                "优先",
            }:
                requirement = "optional"
            items.append((item, requirement or None, item))
    for field, requirement in (
        ("required_skills", "required"),
        ("optional_skills", "optional"),
    ):
        values = payload.get(field)
        if isinstance(values, list):
            for raw in values:
                item = raw if isinstance(raw, dict) else {"name": raw}
                items.append((item, requirement, item))
    return items


def _responsibility_values(payload: dict[str, Any]) -> list[str]:
    values = payload.get("responsibilities")
    if not isinstance(values, list):
        return []
    result = []
    for item in values:
        if isinstance(item, dict):
            value = (
                item.get("description")
                or item.get("text")
                or item.get("responsibility_name")
                or item.get("name")
            )
        else:
            value = item
        if str(value or "").strip():
            result.append(str(value))
    return result


def _responsibility_items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    values = payload.get("responsibilities")
    if not isinstance(values, list):
        return []
    return [
        item if isinstance(item, dict) else {"description": item}
        for item in values
        if str(
            (
                item.get("description")
                or item.get("text")
                or item.get("responsibility_name")
                or item.get("name")
            )
            if isinstance(item, dict)
            else item
            or ""
        ).strip()
    ]


def _capability_graph_payload(prediction: dict[str, Any]) -> dict[str, Any]:
    for field in ("capability_graph", "knowledge_graph", "graph"):
        value = prediction.get(field)
        if isinstance(value, dict):
            return value
    return prediction


def _graph_role_title(payload: dict[str, Any]) -> object:
    role = payload.get("role")
    if isinstance(role, dict):
        return role.get("name") or role.get("normalized_title")
    return payload.get("normalized_title") or payload.get("role_name")


def _normalized_requirement(value: object) -> str | None:
    requirement = normalize_text(value)
    if requirement in {"required", "must", "mandatory", "必备", "必须", "核心"}:
        return "required"
    if requirement in {
        "optional",
        "bonus",
        "preferred",
        "preference",
        "nice_to_have",
        "加分",
        "可选",
        "优先",
    }:
        return "optional"
    return None


def _graph_skill_nodes(
    payload: dict[str, Any],
    resolver: SkillResolver,
) -> set[str]:
    result: set[str] = set()
    values = payload.get("skills")
    if isinstance(values, list):
        for item in values:
            resolved = resolver.resolve(item)
            if str(resolved.key).strip():
                result.add(resolved.key)
    for raw, _, _ in _skill_items(payload):
        result.add(resolver.resolve(raw).key)
    requirements = payload.get("requirements")
    if isinstance(requirements, list):
        for item in requirements:
            if not isinstance(item, dict):
                continue
            candidate = (
                item.get("skill_id")
                or item.get("graph_node_id")
                or item.get("skill_name")
                or item.get("name")
            )
            if str(candidate or "").strip():
                result.add(
                    resolver.resolve(
                        candidate,
                        fallback_name=item.get("skill_name") or item.get("name"),
                    ).key
                )
    return result


def _graph_requirement_edges(
    payload: dict[str, Any],
    resolver: SkillResolver,
) -> set[tuple[str, str]]:
    result: set[tuple[str, str]] = set()
    for raw, requirement, _ in _skill_items(payload):
        normalized = _normalized_requirement(requirement)
        if normalized:
            result.add((resolver.resolve(raw).key, normalized))
    requirements = payload.get("requirements")
    if isinstance(requirements, list):
        for item in requirements:
            if not isinstance(item, dict):
                continue
            requirement = _normalized_requirement(
                item.get("requirement_type")
                or item.get("requirement")
                or item.get("type")
            )
            candidate = (
                item.get("skill_id")
                or item.get("graph_node_id")
                or item.get("skill_name")
                or item.get("name")
            )
            if requirement and str(candidate or "").strip():
                result.add((
                    resolver.resolve(
                        candidate,
                        fallback_name=item.get("skill_name") or item.get("name"),
                    ).key,
                    requirement,
                ))
    return result


def _linked_skill_values(item: dict[str, Any]) -> list[Any]:
    result: list[Any] = []
    for field in ("linked_skill_ids", "skill_ids", "skills"):
        values = item.get(field)
        if isinstance(values, list):
            result.extend(values)
        elif isinstance(values, (str, dict)):
            result.append(values)
    return result


def _graph_responsibility_skill_edges(
    payload: dict[str, Any],
    resolver: SkillResolver,
    responsibility_items: list[dict[str, Any]],
    prediction_to_gold: dict[int, int],
) -> set[tuple[str, str]]:
    result: set[tuple[str, str]] = set()
    references: dict[str, int] = {}
    for index, item in enumerate(responsibility_items):
        references[str(index)] = index
        for field in ("id", "responsibility_id"):
            value = str(item.get(field) or "").strip()
            if value:
                references[value] = index
        name = normalize_key(
            item.get("description")
            or item.get("text")
            or item.get("responsibility_name")
            or item.get("name")
        )
        if name:
            references[name] = index
        responsibility_key = str(
            prediction_to_gold.get(index, f"unmatched_prediction_{index}")
        )
        for value in _linked_skill_values(item):
            result.add((responsibility_key, resolver.resolve(value).key))

    top_level = payload.get("responsibility_skills")
    if isinstance(top_level, list):
        for edge_index, item in enumerate(top_level):
            if not isinstance(item, dict):
                continue
            raw_reference = (
                item.get("responsibility_id")
                or item.get("from_responsibility_id")
                or item.get("responsibility_name")
                or item.get("responsibility")
                or item.get("source")
            )
            reference = str(raw_reference or "").strip()
            prediction_index = references.get(reference)
            if prediction_index is None:
                prediction_index = references.get(normalize_key(reference))
            responsibility_key = str(
                prediction_to_gold.get(
                    prediction_index,
                    f"unmatched_edge_{edge_index}_{normalize_key(reference)}",
                )
            )
            candidate = (
                item.get("skill_id")
                or item.get("target_skill_id")
                or item.get("skill_name")
                or item.get("skill")
                or item.get("target")
            )
            if str(candidate or "").strip():
                result.add((
                    responsibility_key,
                    resolver.resolve(
                        candidate,
                        fallback_name=item.get("skill_name") or item.get("skill"),
                    ).key,
                ))
    return result


def score_jd(
    dataset: BenchmarkDataset,
    predictions: dict[str, dict[str, Any]],
    config: EvaluationConfig,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    resolver = SkillResolver(dataset.skill_catalog)
    inputs = {record["jd_id"]: record for record in dataset.records("jd_inputs", config.split)}
    gold_records = dataset.records("jd_gold", config.split)
    valid_ids = {record["jd_id"] for record in gold_records}
    extra_ids = sorted(set(predictions) - valid_ids)
    if extra_ids:
        raise DatasetValidationError(f"JD predictions contain unknown IDs: {extra_ids[:5]}")

    title_correct = 0
    required_total = required_hit = 0
    aggregate_core = Counts()
    aggregate_skills = Counts()
    aggregate_typed = Counts()
    aggregate_responsibilities = Counts()
    aggregate_graph_nodes = Counts()
    aggregate_graph_relations = Counts()
    aggregate_graph_responsibility_skills = Counts()
    sample_core_counts: list[Counts] = []
    sample_graph_node_counts: list[Counts] = []
    sample_graph_relation_counts: list[Counts] = []
    sample_skill_f1: list[float] = []
    graph_required_total = graph_required_hit = 0
    errors: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    unknown_skill_predictions = 0
    duplicate_skill_predictions = 0

    for gold_record in gold_records:
        jd_id = str(gold_record["jd_id"])
        gold = gold_record.get("gold") or {}
        prediction_record = predictions.get(jd_id)
        prediction = _prediction_payload(prediction_record)
        missing_prediction = not prediction

        expected_title = normalize_title(gold.get("normalized_title"))
        actual_title = normalize_title(
            prediction.get("normalized_title") or prediction.get("role_name")
        )
        title_counts = scalar_counts(expected_title, actual_title)
        if title_counts.tp:
            title_correct += 1
        else:
            errors.append({
                "sample_id": jd_id,
                "task": "jd_title",
                "error_type": "wrong_normalization" if actual_title else "missed_entity",
                "gold": gold.get("normalized_title"),
                "prediction": prediction.get("normalized_title") or prediction.get("role_name"),
                "severity": "high",
            })

        expected_typed: set[tuple[str, str]] = set()
        expected_skills: set[str] = set()
        expected_required: set[str] = set()
        for item in gold.get("skills") or []:
            resolved = resolver.resolve(item)
            requirement = str(item.get("requirement_type") or "")
            expected_skills.add(resolved.key)
            expected_typed.add((resolved.key, requirement))
            if requirement == "required":
                expected_required.add(resolved.key)

        actual_typed: set[tuple[str, str]] = set()
        actual_skills: set[str] = set()
        raw_skill_count = 0
        for raw, requirement, item in _skill_items(prediction):
            raw_skill_count += 1
            resolved = resolver.resolve(raw)
            if not resolved.known:
                unknown_skill_predictions += 1
            actual_skills.add(resolved.key)
            if requirement in {"required", "optional"}:
                actual_typed.add((resolved.key, requirement))
        duplicate_skill_predictions += max(0, raw_skill_count - len(actual_skills))

        skill_counts = set_counts(expected_skills, actual_skills)
        typed_counts = set_counts(expected_typed, actual_typed)
        aggregate_skills.add(skill_counts)
        aggregate_typed.add(typed_counts)
        sample_skill_f1.append(_counts_f1(skill_counts))
        required_total += len(expected_required)
        required_hit += len(expected_required & actual_skills)
        if skill_counts.fp or skill_counts.fn:
            errors.append({
                "sample_id": jd_id,
                "task": "jd_skill_extraction",
                "error_type": "skill_set_mismatch",
                "gold": sorted(expected_skills),
                "prediction": sorted(actual_skills),
                "severity": "high",
            })
        if typed_counts.fp or typed_counts.fn:
            errors.append({
                "sample_id": jd_id,
                "task": "jd_skill_type",
                "error_type": "wrong_category",
                "gold": sorted([list(item) for item in expected_typed]),
                "prediction": sorted([list(item) for item in actual_typed]),
                "severity": "high",
            })

        expected_responsibilities = [
            str(item.get("description") or item.get("responsibility_name") or "")
            for item in gold.get("responsibilities") or []
        ]
        actual_responsibilities = _responsibility_values(prediction)
        responsibility_counts, responsibility_pairs = match_responsibilities(
            expected_responsibilities, actual_responsibilities
        )
        aggregate_responsibilities.add(responsibility_counts)
        if responsibility_counts.fp or responsibility_counts.fn:
            errors.append({
                "sample_id": jd_id,
                "task": "jd_responsibility_extraction",
                "error_type": "responsibility_set_mismatch",
                "gold": expected_responsibilities,
                "prediction": actual_responsibilities,
                "severity": "medium",
            })

        graph = _capability_graph_payload(prediction)
        actual_graph_role = normalize_title(_graph_role_title(graph))
        graph_role_counts = set_counts(
            {expected_title} if expected_title else set(),
            {actual_graph_role} if actual_graph_role else set(),
        )
        graph_expected_skills = expected_skills
        graph_actual_skills = _graph_skill_nodes(graph, resolver)
        graph_skill_counts = set_counts(graph_expected_skills, graph_actual_skills)
        graph_responsibility_items = _responsibility_items(graph)
        graph_actual_responsibilities = [
            str(
                item.get("description")
                or item.get("text")
                or item.get("responsibility_name")
                or item.get("name")
                or ""
            )
            for item in graph_responsibility_items
        ]
        graph_responsibility_counts, graph_pairs = match_responsibilities(
            expected_responsibilities,
            graph_actual_responsibilities,
        )
        graph_node_counts = Counts()
        graph_node_counts.add(graph_role_counts)
        graph_node_counts.add(graph_skill_counts)
        graph_node_counts.add(graph_responsibility_counts)
        aggregate_graph_nodes.add(graph_node_counts)
        sample_graph_node_counts.append(graph_node_counts)

        expected_requirement_edges = expected_typed
        actual_requirement_edges = _graph_requirement_edges(graph, resolver)
        expected_role_requirement_edges = {
            (expected_title, skill, requirement)
            for skill, requirement in expected_requirement_edges
        }
        actual_role_requirement_edges = {
            (actual_graph_role, skill, requirement)
            for skill, requirement in actual_requirement_edges
        }
        graph_requirement_counts = set_counts(
            expected_role_requirement_edges,
            actual_role_requirement_edges,
        )
        graph_required_total += len(expected_required)
        graph_required_hit += len(
            {
                (expected_title, skill)
                for skill in expected_required
            }
            & {
                (actual_graph_role, skill)
                for skill, requirement in actual_requirement_edges
                if requirement == "required"
            }
        )
        expected_responsibility_skill_edges = {
            (str(index), resolver.resolve(skill_id).key)
            for index, item in enumerate(gold.get("responsibilities") or [])
            if isinstance(item, dict)
            for skill_id in item.get("linked_skill_ids") or []
        }
        prediction_to_gold = {
            prediction_index: gold_index
            for gold_index, prediction_index, _ in graph_pairs
        }
        expected_role_responsibility_edges = {
            (expected_title, str(index))
            for index in range(len(expected_responsibilities))
        }
        actual_role_responsibility_edges = {
            (
                actual_graph_role,
                str(
                    prediction_to_gold.get(
                        index,
                        f"unmatched_prediction_{index}",
                    )
                ),
            )
            for index in range(len(graph_actual_responsibilities))
        }
        graph_role_responsibility_counts = set_counts(
            expected_role_responsibility_edges,
            actual_role_responsibility_edges,
        )
        actual_responsibility_skill_edges = _graph_responsibility_skill_edges(
            graph,
            resolver,
            graph_responsibility_items,
            prediction_to_gold,
        )
        graph_responsibility_skill_counts = set_counts(
            expected_responsibility_skill_edges,
            actual_responsibility_skill_edges,
        )
        aggregate_graph_responsibility_skills.add(
            graph_responsibility_skill_counts
        )
        graph_relation_counts = Counts()
        graph_relation_counts.add(graph_role_responsibility_counts)
        graph_relation_counts.add(graph_requirement_counts)
        graph_relation_counts.add(graph_responsibility_skill_counts)
        aggregate_graph_relations.add(graph_relation_counts)
        sample_graph_relation_counts.append(graph_relation_counts)
        if graph_node_counts.fp or graph_node_counts.fn:
            errors.append({
                "sample_id": jd_id,
                "task": "capability_graph_nodes",
                "error_type": "graph_node_mismatch",
                "gold": {
                    "role": expected_title,
                    "skills": sorted(graph_expected_skills),
                    "responsibility_count": len(expected_responsibilities),
                },
                "prediction": {
                    "role": normalize_title(_graph_role_title(graph)),
                    "skills": sorted(graph_actual_skills),
                    "responsibility_count": len(graph_actual_responsibilities),
                },
                "severity": "high",
            })
        if graph_relation_counts.fp or graph_relation_counts.fn:
            errors.append({
                "sample_id": jd_id,
                "task": "capability_graph_relations",
                "error_type": "graph_relation_mismatch",
                "gold": {
                    "role_responsibilities": sorted(
                        expected_role_responsibility_edges
                    ),
                    "requirements": sorted(expected_role_requirement_edges),
                    "responsibility_skills": sorted(
                        expected_responsibility_skill_edges
                    ),
                },
                "prediction": {
                    "role_responsibilities": sorted(
                        actual_role_responsibility_edges
                    ),
                    "requirements": sorted(actual_role_requirement_edges),
                    "responsibility_skills": sorted(
                        actual_responsibility_skill_edges
                    ),
                },
                "severity": "high",
            })

        core_counts = Counts()
        core_counts.add(title_counts)
        core_counts.add(typed_counts)
        core_counts.add(responsibility_counts)
        aggregate_core.add(core_counts)
        sample_core_counts.append(core_counts)
        rows.append({
            "sample_id": jd_id,
            "split": config.split,
            "difficulty": inputs[jd_id].get("difficulty"),
            "format_type": inputs[jd_id].get("format_type"),
            "role_family": gold.get("role_family"),
            "core_f1": _counts_f1(core_counts),
            "skill_f1": _counts_f1(skill_counts),
            "responsibility_f1": _counts_f1(responsibility_counts),
            "capability_graph_node_f1": _counts_f1(graph_node_counts),
            "capability_graph_relation_f1": _counts_f1(graph_relation_counts),
            "title_correct": bool(title_counts.tp),
            "prediction_missing": missing_prediction,
            "latency_ms": (prediction_record or {}).get("latency_ms"),
        })

    sample_count = len(gold_records)
    metrics = {
        "sample_count": sample_count,
        "prediction_count": sum(1 for row in rows if not row["prediction_missing"]),
        "prediction_coverage": round(
            sum(1 for row in rows if not row["prediction_missing"]) / sample_count,
            6,
        ) if sample_count else 0.0,
        "jd_core_micro": aggregate_core.to_dict(),
        "jd_core_macro_f1": round(mean(row["core_f1"] for row in rows), 6),
        "jd_core_micro_f1_ci95": _bootstrap_counts(sample_core_counts, config),
        "title_accuracy": round(title_correct / sample_count, 6) if sample_count else 0.0,
        "skill_entity_micro": aggregate_skills.to_dict(),
        "skill_entity_macro_f1": round(mean(sample_skill_f1), 6),
        "typed_skill_micro": aggregate_typed.to_dict(),
        "required_skill_recall": round(required_hit / required_total, 6) if required_total else 1.0,
        "responsibility_micro": aggregate_responsibilities.to_dict(),
        "capability_graph_node_micro": aggregate_graph_nodes.to_dict(),
        "capability_graph_node_macro_f1": round(
            mean(_counts_f1(item) for item in sample_graph_node_counts), 6
        ),
        "capability_graph_node_micro_f1_ci95": _bootstrap_counts(
            sample_graph_node_counts, config
        ),
        "capability_graph_relation_micro": aggregate_graph_relations.to_dict(),
        "capability_graph_relation_macro_f1": round(
            mean(_counts_f1(item) for item in sample_graph_relation_counts), 6
        ),
        "capability_graph_relation_micro_f1_ci95": _bootstrap_counts(
            sample_graph_relation_counts, config
        ),
        "capability_graph_responsibility_skill_micro": (
            aggregate_graph_responsibility_skills.to_dict()
        ),
        "capability_graph_required_skill_recall": round(
            graph_required_hit / graph_required_total, 6
        ) if graph_required_total else 1.0,
        "unknown_skill_prediction_count": unknown_skill_predictions,
        "duplicate_skill_prediction_count": duplicate_skill_predictions,
        "supported_gold_fields": [
            "normalized_title",
            "responsibilities",
            "skills.skill_id",
            "skills.requirement_type",
            "capability_graph.nodes",
            "capability_graph.requirements",
            "capability_graph.responsibility_skills",
        ],
        "unsupported_gold_fields": [
            "industry",
            "city",
            "education_min",
            "experience_min_years",
            "experience_max_years",
            "is_current",
            "duplicate_cluster_id",
            "skills.required_level",
            "skills.hard_gate",
            "evidence_spans",
        ],
    }
    return metrics, errors, rows


def _education_tuple(item: dict[str, Any]) -> tuple[str, str, str]:
    return (
        normalize_key(item.get("degree") or item.get("degree_level") or item.get("degree_label")),
        normalize_key(item.get("major")),
        normalize_key(item.get("school_name") or item.get("school")),
    )


def _project_name(item: dict[str, Any]) -> str:
    return str(item.get("project_name") or item.get("name") or item.get("title") or "")


def _project_link(item: dict[str, Any]) -> str | None:
    if item.get("project_id"):
        return str(item["project_id"])
    if item.get("project"):
        return str(item["project"])
    for evidence in item.get("evidence_items") or []:
        if isinstance(evidence, dict):
            if evidence.get("project_id"):
                return str(evidence["project_id"])
            if evidence.get("project_name"):
                return str(evidence["project_name"])
    return None


def _evidence_locations(item: dict[str, Any]) -> tuple[set[int], list[tuple[int, int]]]:
    lines: set[int] = set()
    spans: list[tuple[int, int]] = []
    if isinstance(item.get("evidence_line"), int) and not isinstance(
        item.get("evidence_line"), bool
    ):
        lines.add(int(item["evidence_line"]))
    if (
        isinstance(item.get("evidence_start"), int)
        and not isinstance(item.get("evidence_start"), bool)
        and isinstance(item.get("evidence_end"), int)
        and not isinstance(item.get("evidence_end"), bool)
    ):
        spans.append((int(item["evidence_start"]), int(item["evidence_end"])))
    for evidence in item.get("evidence_items") or []:
        if not isinstance(evidence, dict):
            continue
        location = evidence.get("source_location") or {}
        if (
            isinstance(location, dict)
            and isinstance(location.get("line"), int)
            and not isinstance(location.get("line"), bool)
        ):
            lines.add(int(location["line"]))
        if (
            isinstance(location, dict)
            and isinstance(location.get("start"), int)
            and not isinstance(location.get("start"), bool)
            and isinstance(location.get("end"), int)
            and not isinstance(location.get("end"), bool)
        ):
            spans.append((int(location["start"]), int(location["end"])))
    return lines, spans


def _span_iou(left: tuple[int, int], right: tuple[int, int]) -> float:
    intersection = max(0, min(left[1], right[1]) - max(left[0], right[0]))
    union = max(left[1], right[1]) - min(left[0], right[0])
    return intersection / union if union else 0.0


def score_resume(
    dataset: BenchmarkDataset,
    predictions: dict[str, dict[str, Any]],
    config: EvaluationConfig,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    resolver = SkillResolver(dataset.skill_catalog)
    inputs = {
        record["resume_id"]: record
        for record in dataset.records("resume_inputs", config.split)
    }
    gold_records = dataset.records("resume_gold", config.split)
    valid_ids = {record["resume_id"] for record in gold_records}
    extra_ids = sorted(set(predictions) - valid_ids)
    if extra_ids:
        raise DatasetValidationError(f"Resume predictions contain unknown IDs: {extra_ids[:5]}")

    aggregate_skills = Counts()
    aggregate_projects = Counts()
    sample_skill_counts: list[Counts] = []
    exact_levels = adjacent_levels = matched_exact_levels = matched_level_total = 0
    level_total = 0
    project_link_tp = project_link_fp = project_link_fn = 0
    project_link_total = 0
    evidence_correct = evidence_total = 0
    name_correct = title_correct = 0
    industry_counts = Counts()
    education_counts = Counts()
    duplicate_skill_predictions = unknown_skill_predictions = 0
    errors: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []

    for gold_record in gold_records:
        resume_id = str(gold_record["resume_id"])
        gold = gold_record.get("gold") or {}
        prediction_record = predictions.get(resume_id)
        prediction = _prediction_payload(prediction_record)
        missing_prediction = not prediction

        gold_skill_by_key: dict[str, dict[str, Any]] = {}
        for item in gold.get("skills") or []:
            gold_skill_by_key[resolver.resolve(item).key] = item
        prediction_skill_by_key: dict[str, dict[str, Any]] = {}
        raw_prediction_skills = prediction.get("skills")
        if not isinstance(raw_prediction_skills, list):
            raw_prediction_skills = []
        for raw in raw_prediction_skills:
            item = raw if isinstance(raw, dict) else {"name": raw}
            resolved = resolver.resolve(item)
            if not resolved.known:
                unknown_skill_predictions += 1
            existing = prediction_skill_by_key.get(resolved.key)
            if existing is None or float(item.get("confidence") or 0.0) > float(existing.get("confidence") or 0.0):
                prediction_skill_by_key[resolved.key] = item
        duplicate_skill_predictions += max(
            0, len(raw_prediction_skills) - len(prediction_skill_by_key)
        )
        skill_counts = set_counts(gold_skill_by_key, prediction_skill_by_key)
        aggregate_skills.add(skill_counts)
        sample_skill_counts.append(skill_counts)
        if skill_counts.fp or skill_counts.fn:
            errors.append({
                "sample_id": resume_id,
                "task": "resume_skill_extraction",
                "error_type": "skill_set_mismatch",
                "gold": sorted(gold_skill_by_key),
                "prediction": sorted(prediction_skill_by_key),
                "severity": "high",
            })

        prediction_projects = [
            item for item in prediction.get("projects") or [] if isinstance(item, dict)
        ]
        gold_projects = [item for item in gold.get("projects") or [] if isinstance(item, dict)]
        project_counts, project_pairs = match_responsibilities(
            [_project_name(item) for item in gold_projects],
            [_project_name(item) for item in prediction_projects],
        )
        aggregate_projects.add(project_counts)
        prediction_project_to_gold: dict[str, str] = {}
        for gold_index, prediction_index, _ in project_pairs:
            gold_id = str(gold_projects[gold_index].get("project_id") or "")
            prediction_id = str(prediction_projects[prediction_index].get("id") or prediction_projects[prediction_index].get("project_id") or "")
            prediction_name = normalize_key(_project_name(prediction_projects[prediction_index]))
            if prediction_id:
                prediction_project_to_gold[prediction_id] = gold_id
            if prediction_name:
                prediction_project_to_gold[prediction_name] = gold_id

        for skill_key, gold_skill in gold_skill_by_key.items():
            predicted_skill = prediction_skill_by_key.get(skill_key)
            expected_level = level_number(gold_skill.get("proficiency_level"))
            actual_level = level_number(
                (predicted_skill or {}).get("proficiency")
                or (predicted_skill or {}).get("level")
                or (predicted_skill or {}).get("proficiency_level")
            )
            if expected_level is not None:
                level_total += 1
                if predicted_skill is not None:
                    matched_level_total += 1
                if actual_level == expected_level:
                    exact_levels += 1
                    matched_exact_levels += 1
                if actual_level is not None and abs(actual_level - expected_level) <= 1:
                    adjacent_levels += 1

            expected_project = str(gold_skill.get("project_id") or "")
            if expected_project:
                project_link_total += 1
                actual_project = _project_link(predicted_skill or {})
                mapped_project = None
                if actual_project:
                    mapped_project = prediction_project_to_gold.get(actual_project)
                    if mapped_project is None:
                        mapped_project = prediction_project_to_gold.get(
                            normalize_key(actual_project)
                        )
                    if mapped_project is None and actual_project == expected_project:
                        mapped_project = actual_project
                if mapped_project == expected_project and predicted_skill:
                    project_link_tp += 1
                else:
                    project_link_fn += 1
                    if actual_project:
                        project_link_fp += 1

            evidence_total += 1
            lines, spans = _evidence_locations(predicted_skill or {})
            gold_line = gold_skill.get("evidence_line")
            gold_span = (gold_skill.get("evidence_start"), gold_skill.get("evidence_end"))
            located = isinstance(gold_line, int) and gold_line in lines
            if not located and all(isinstance(value, int) for value in gold_span):
                located = any(_span_iou(span, gold_span) >= 0.5 for span in spans)
            if located:
                evidence_correct += 1

        for skill_key, predicted_skill in prediction_skill_by_key.items():
            if skill_key not in gold_skill_by_key and _project_link(predicted_skill):
                project_link_fp += 1

        basic = prediction.get("basic_info") or {}
        gold_basic = gold.get("basic_info") or {}
        if normalize_key(basic.get("name") or prediction.get("name")) == normalize_key(gold_basic.get("name")):
            name_correct += 1
        if normalize_title(basic.get("target_role") or basic.get("title") or prediction.get("title")) == normalize_title(gold_basic.get("target_role")):
            title_correct += 1

        gold_industries = {normalize_key(item) for item in gold.get("industries") or []}
        predicted_industries = {normalize_key(item) for item in prediction.get("industries") or []}
        industry_counts.add(set_counts(gold_industries, predicted_industries))
        gold_education = {_education_tuple(item) for item in gold.get("education") or []}
        predicted_education = {
            _education_tuple(item)
            for item in prediction.get("education") or []
            if isinstance(item, dict)
        }
        education_counts.add(set_counts(gold_education, predicted_education))

        rows.append({
            "sample_id": resume_id,
            "split": config.split,
            "document_format": inputs[resume_id].get("document_format"),
            "difficulty": inputs[resume_id].get("difficulty"),
            "skill_f1": _counts_f1(skill_counts),
            "project_f1": _counts_f1(project_counts),
            "prediction_missing": missing_prediction,
            "latency_ms": (prediction_record or {}).get("latency_ms"),
        })

    sample_count = len(gold_records)
    link_counts = Counts(tp=project_link_tp, fp=project_link_fp, fn=project_link_fn)
    metrics = {
        "sample_count": sample_count,
        "prediction_count": sum(1 for row in rows if not row["prediction_missing"]),
        "prediction_coverage": round(
            sum(1 for row in rows if not row["prediction_missing"]) / sample_count,
            6,
        ) if sample_count else 0.0,
        "skill_entity_micro": aggregate_skills.to_dict(),
        "skill_entity_macro_f1": round(mean(_counts_f1(item) for item in sample_skill_counts), 6),
        "skill_entity_micro_f1_ci95": _bootstrap_counts(sample_skill_counts, config),
        "proficiency_exact_accuracy": round(exact_levels / level_total, 6) if level_total else 0.0,
        "proficiency_adjacent_accuracy": round(adjacent_levels / level_total, 6) if level_total else 0.0,
        "matched_skill_proficiency_exact_accuracy": round(
            matched_exact_levels / matched_level_total, 6
        ) if matched_level_total else 0.0,
        "project_entity_micro": aggregate_projects.to_dict(),
        "project_link_micro": link_counts.to_dict(),
        "project_link_accuracy": round(
            project_link_tp / project_link_total, 6
        ) if project_link_total else 1.0,
        "project_link_gold_count": project_link_total,
        "evidence_localization_accuracy": round(evidence_correct / evidence_total, 6) if evidence_total else 0.0,
        "name_accuracy": round(name_correct / sample_count, 6) if sample_count else 0.0,
        "target_role_accuracy": round(title_correct / sample_count, 6) if sample_count else 0.0,
        "industry_micro": industry_counts.to_dict(),
        "education_micro": education_counts.to_dict(),
        "unknown_skill_prediction_count": unknown_skill_predictions,
        "duplicate_skill_prediction_count": duplicate_skill_predictions,
        "unsupported_gold_fields": [
            "experience_years",
            "basic_info.current_city",
            "basic_info.preferred_cities",
        ],
    }
    return metrics, errors, rows


def _skill_set(
    payload: dict[str, Any],
    field: str | Iterable[str],
    resolver: SkillResolver,
) -> set[str]:
    fields = (field,) if isinstance(field, str) else tuple(field)
    result = set()
    for field_name in fields:
        raw_values = payload.get(field_name)
        if isinstance(raw_values, (str, dict)):
            values = [raw_values]
        elif isinstance(raw_values, (list, tuple, set)):
            values = raw_values
        else:
            continue
        for value in values:
            if isinstance(value, dict):
                candidate = (
                    value.get("skill_id")
                    or value.get("graph_node_id")
                    or value.get("name")
                )
                if not str(candidate or "").strip():
                    continue
                result.add(
                    resolver.resolve(candidate, fallback_name=value.get("name")).key
                )
            else:
                if str(value or "").strip():
                    result.add(resolver.resolve(value).key)
    return result


def _transfer_set(payload: dict[str, Any], resolver: SkillResolver) -> set[tuple[str, str]]:
    values = payload.get("transferable_skills")
    if not isinstance(values, list):
        return set()
    result = set()
    for value in values:
        if not isinstance(value, dict):
            continue
        source = resolver.resolve(
            value.get("from_skill_id") or value.get("source_skill_id") or value.get("from_skill"),
            fallback_name=value.get("from_skill"),
        ).key
        target = resolver.resolve(
            value.get("target_skill_id") or value.get("skill_id") or value.get("name"),
            fallback_name=value.get("target_skill") or value.get("name"),
        ).key
        result.add((source, target))
    return result


def _matching_strata(rows: list[dict[str, Any]], field: str) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(str(row.get(field) or "unknown"), []).append(row)
    result = []
    for value, items in sorted(groups.items()):
        classified = classification_metrics(
            [item["gold_label"] for item in items],
            [item["prediction_label"] for item in items],
        )
        result.append({
            "dimension": field,
            "value": value,
            "sample_count": len(items),
            "accuracy": classified["accuracy"],
            "macro_f1": classified["macro_f1"],
        })
    return result


def score_matching(
    dataset: BenchmarkDataset,
    predictions: dict[str, dict[str, Any]],
    config: EvaluationConfig,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    resolver = SkillResolver(dataset.skill_catalog)
    gold_records = dataset.records("matching_gold", config.split)
    valid_ids = {record["case_id"] for record in gold_records}
    extra_ids = sorted(set(predictions) - valid_ids)
    if extra_ids:
        raise DatasetValidationError(f"Matching predictions contain unknown IDs: {extra_ids[:5]}")

    gold_labels: list[str] = []
    prediction_labels: list[str] = []
    hard_gate_total = hard_gate_missed = hard_gate_correct = 0
    gap_counts = Counts()
    missing_counts = Counts()
    insufficient_counts = Counts()
    transfer_counts = Counts()
    status_counts = {
        status: Counts()
        for status in ("matched", "partial", "missing", "insufficient_evidence")
    }
    status_gold: list[str] = []
    status_prediction: list[str] = []
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    status_fields = {
        "matched": "matched_skill_ids",
        "partial": "partial_skill_ids",
        "missing": "missing_skill_ids",
        "insufficient_evidence": "insufficient_evidence_ids",
    }
    prediction_status_fields: dict[str, tuple[str, ...]] = {
        "matched": ("matched_skill_ids", "matched_skills"),
        "partial": ("partial_skill_ids", "partial_skills"),
        "missing": ("missing_skill_ids", "missing_skills"),
        "insufficient_evidence": (
            "insufficient_evidence_ids",
            "insufficient_evidence_skills",
        ),
    }
    status_conflict_count = 0
    status_extra_prediction_count = 0

    for record in gold_records:
        case_id = str(record["case_id"])
        gold = record.get("gold") or {}
        prediction_record = predictions.get(case_id)
        prediction = _prediction_payload(prediction_record)
        explicit_label = normalize_text(prediction.get("label"))
        has_score = "score" in prediction
        has_gate = "hard_gate_passed" in prediction
        score_value = prediction.get("score")
        gate_value = prediction.get("hard_gate_passed")
        valid_score = (
            isinstance(score_value, (int, float))
            and not isinstance(score_value, bool)
            and math.isfinite(float(score_value))
            and 0.0 <= float(score_value) <= 100.0
        )
        valid_gate = isinstance(gate_value, bool)
        if valid_score and valid_gate:
            predicted_label = derive_match_label(
                float(score_value),
                gate_value,
                high_threshold=config.high_threshold,
                low_threshold=config.low_threshold,
            )
            if explicit_label in {"high", "medium", "low"} and explicit_label != predicted_label:
                errors.append({
                    "sample_id": case_id,
                    "task": "matching_label",
                    "error_type": "label_score_conflict",
                    "gold": gold.get("label"),
                    "prediction": {"explicit": explicit_label, "derived": predicted_label},
                    "severity": "medium",
                })
        elif (
            not has_score
            and (not has_gate or valid_gate)
            and explicit_label in {"high", "medium", "low"}
        ):
            if valid_gate and gate_value is False:
                predicted_label = "low"
                if explicit_label != predicted_label:
                    errors.append({
                        "sample_id": case_id,
                        "task": "matching_label",
                        "error_type": "label_hard_gate_conflict",
                        "gold": gold.get("label"),
                        "prediction": {
                            "explicit": explicit_label,
                            "derived": predicted_label,
                        },
                        "severity": "medium",
                    })
            else:
                predicted_label = str(explicit_label)
        else:
            predicted_label = "invalid"

        gold_label = str(gold.get("label"))
        gold_labels.append(gold_label)
        prediction_labels.append(predicted_label)
        if gold_label != predicted_label:
            errors.append({
                "sample_id": case_id,
                "task": "matching_label",
                "error_type": "wrong_match_label" if predicted_label != "invalid" else "missing_prediction",
                "gold": gold_label,
                "prediction": predicted_label,
                "severity": "high",
            })

        gold_gate = bool(gold.get("hard_gate_passed"))
        if valid_gate and gate_value == gold_gate:
            hard_gate_correct += 1
        if not gold_gate:
            hard_gate_total += 1
            if gate_value is not False:
                hard_gate_missed += 1

        gold_missing = _skill_set(gold, "missing_skill_ids", resolver)
        gold_insufficient = _skill_set(gold, "insufficient_evidence_ids", resolver)
        predicted_missing = _skill_set(
            prediction, prediction_status_fields["missing"], resolver
        )
        predicted_insufficient = _skill_set(
            prediction,
            prediction_status_fields["insufficient_evidence"],
            resolver,
        )
        missing_counts.add(set_counts(gold_missing, predicted_missing))
        insufficient_counts.add(set_counts(gold_insufficient, predicted_insufficient))
        gap_counts.add(
            set_counts(
                gold_missing | gold_insufficient,
                predicted_missing | predicted_insufficient,
            )
        )
        transfer_counts.add(
            set_counts(
                _transfer_set(gold, resolver),
                _transfer_set(prediction, resolver),
            )
        )

        gold_status_by_skill: dict[str, str] = {}
        predicted_status_candidates: dict[str, set[str]] = {}
        for status, field in status_fields.items():
            gold_status_skills = _skill_set(gold, field, resolver)
            predicted_status_skills = _skill_set(
                prediction, prediction_status_fields[status], resolver
            )
            status_counts[status].add(
                set_counts(gold_status_skills, predicted_status_skills)
            )
            for skill in gold_status_skills:
                gold_status_by_skill[skill] = status
        for status, fields in prediction_status_fields.items():
            for skill in _skill_set(prediction, fields, resolver):
                predicted_status_candidates.setdefault(skill, set()).add(status)
        status_extra_prediction_count += len(
            set(predicted_status_candidates) - set(gold_status_by_skill)
        )
        for skill, gold_status in gold_status_by_skill.items():
            status_gold.append(gold_status)
            candidates = predicted_status_candidates.get(skill, set())
            if len(candidates) == 1:
                status_prediction.append(next(iter(candidates)))
            else:
                status_prediction.append("invalid")
                if len(candidates) > 1:
                    status_conflict_count += 1

        rows.append({
            "sample_id": case_id,
            "case_id": case_id,
            "job_id": record.get("job_id"),
            "resume_id": record.get("resume_id"),
            "scenario": record.get("scenario"),
            "gold_label": gold_label,
            "prediction_label": predicted_label,
            "correct": gold_label == predicted_label,
            "prediction_missing": not prediction,
            "score": score_value if valid_score else None,
            "hard_gate_passed": gate_value if valid_gate else None,
            "latency_ms": (prediction_record or {}).get("latency_ms"),
        })

    classified = classification_metrics(gold_labels, prediction_labels)
    classified["accuracy_ci95_clustered_by_job"] = clustered_accuracy_interval(
        [(str(row["job_id"]), bool(row["correct"])) for row in rows],
        iterations=config.bootstrap_iterations,
        seed=config.seed,
    )
    classified.update({
        "prediction_count": sum(1 for row in rows if not row["prediction_missing"]),
        "prediction_coverage": round(
            sum(1 for row in rows if not row["prediction_missing"]) / len(rows), 6
        ) if rows else 0.0,
        "hard_gate_accuracy": round(hard_gate_correct / len(rows), 6) if rows else 0.0,
        "hard_gate_case_miss_rate": round(hard_gate_missed / hard_gate_total, 6) if hard_gate_total else 0.0,
        "missing_gap_micro": missing_counts.to_dict(),
        "insufficient_evidence_micro": insufficient_counts.to_dict(),
        "actionable_gap_micro": gap_counts.to_dict(),
        "transfer_relation_micro": transfer_counts.to_dict(),
        "skill_status_classification": classification_metrics(
            status_gold,
            status_prediction,
            labels=("matched", "partial", "missing", "insufficient_evidence"),
        ),
        "skill_status_by_category": {
            status: counts.to_dict() for status, counts in status_counts.items()
        },
        "skill_status_conflict_count": status_conflict_count,
        "skill_status_extra_prediction_count": status_extra_prediction_count,
        "thresholds": {
            "high": config.high_threshold,
            "low": config.low_threshold,
            "hard_gate_precedence": True,
        },
        "gold_source": "matching_gold.gold.label",
        "reference_rule_used_as_gold": False,
    })
    strata = [
        *_matching_strata(rows, "scenario"),
        *_matching_strata(rows, "job_id"),
    ]
    return classified, errors, rows, strata


def _group_mean_rows(
    track: str,
    rows: list[dict[str, Any]],
    fields: Iterable[str],
    metric: str,
) -> list[dict[str, Any]]:
    result = []
    for field in fields:
        groups: dict[str, list[float]] = {}
        for row in rows:
            groups.setdefault(str(row.get(field) or "unknown"), []).append(float(row[metric]))
        for value, values in sorted(groups.items()):
            result.append({
                "track": track,
                "dimension": field,
                "value": value,
                "sample_count": len(values),
                "metric": metric,
                "score": round(mean(values), 6),
            })
    return result


def score_prediction_directory(
    dataset: BenchmarkDataset,
    prediction_directory: str | Path,
    *,
    tracks: Iterable[str],
    config: EvaluationConfig,
) -> dict[str, Any]:
    selected = list(dict.fromkeys(tracks))
    unsupported = [track for track in selected if track not in TRACK_FILES]
    if unsupported:
        raise DatasetValidationError(f"Unsupported evaluation tracks: {unsupported}")
    prediction_sets = load_prediction_directory(prediction_directory, selected)
    metrics: dict[str, Any] = {}
    all_errors: list[dict[str, Any]] = []
    stratified: list[dict[str, Any]] = []
    detail_rows: dict[str, list[dict[str, Any]]] = {}

    if "jd" in selected:
        value, errors, rows = score_jd(dataset, prediction_sets["jd"], config)
        metrics["jd"] = value
        all_errors.extend(errors)
        detail_rows["jd"] = rows
        stratified.extend(
            _group_mean_rows("jd", rows, ("difficulty", "format_type", "role_family"), "core_f1")
        )
    if "resume" in selected:
        value, errors, rows = score_resume(dataset, prediction_sets["resume"], config)
        metrics["resume"] = value
        all_errors.extend(errors)
        detail_rows["resume"] = rows
        stratified.extend(
            _group_mean_rows("resume", rows, ("difficulty", "document_format"), "skill_f1")
        )
    if "matching" in selected:
        value, errors, rows, matching_strata = score_matching(
            dataset, prediction_sets["matching"], config
        )
        metrics["matching"] = value
        all_errors.extend(errors)
        detail_rows["matching"] = rows
        stratified.extend({"track": "matching", **item} for item in matching_strata)

    gates: dict[str, dict[str, Any]] = {}
    if "jd" in metrics:
        actual = float(metrics["jd"]["jd_core_micro"]["f1"])
        gates["jd_core_micro_f1"] = {"actual": actual, "target": 0.90, "passed": actual >= 0.90}
        graph_node_f1 = float(
            metrics["jd"]["capability_graph_node_micro"]["f1"]
        )
        graph_relation_f1 = float(
            metrics["jd"]["capability_graph_relation_micro"]["f1"]
        )
        graph_required_recall = float(
            metrics["jd"]["capability_graph_required_skill_recall"]
        )
        gates["capability_graph_node_f1"] = {
            "actual": graph_node_f1,
            "target": 0.90,
            "passed": graph_node_f1 >= 0.90,
        }
        gates["capability_graph_relation_f1"] = {
            "actual": graph_relation_f1,
            "target": 0.90,
            "passed": graph_relation_f1 >= 0.90,
        }
        gates["capability_graph_required_skill_recall"] = {
            "actual": graph_required_recall,
            "target": 0.95,
            "passed": graph_required_recall >= 0.95,
        }
    if "resume" in metrics:
        actual = float(metrics["resume"]["skill_entity_micro"]["f1"])
        gates["resume_skill_micro_f1"] = {"actual": actual, "target": 0.90, "passed": actual >= 0.90}
    if "matching" in metrics:
        accuracy = float(metrics["matching"]["accuracy"])
        macro_f1 = float(metrics["matching"]["macro_f1"])
        gates["matching_accuracy"] = {"actual": accuracy, "target": 0.90, "passed": accuracy >= 0.90}
        gates["matching_macro_f1"] = {"actual": macro_f1, "target": 0.90, "passed": macro_f1 >= 0.90}

    return {
        "evaluation_id": f"eval_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        "dataset_id": dataset.dataset_id,
        "dataset_sha256": dataset.dataset_sha256,
        "split": config.split,
        "tracks": selected,
        "metrics": metrics,
        "gates": gates,
        "status": "passed" if gates and all(item["passed"] for item in gates.values()) else "not_passed",
        "stratified_metrics": stratified,
        "errors": all_errors,
        "detail_rows": detail_rows,
        "scored_at": datetime.now(timezone.utc).isoformat(),
    }
