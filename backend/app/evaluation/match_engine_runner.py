from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterable, Iterator
from time import perf_counter

from app.evaluation.dataset import BenchmarkDataset, DatasetValidationError
from app.evaluation.normalize import level_name


TRANSFER_MODES = {"none", "system", "dev_calibrated"}
MATCHER_PREDICTION_SCHEMA_VERSION = 1
_RESUME_CONTRACT_FIELDS = (
    "runner",
    "dataset_id",
    "dataset_sha256",
    "split",
    "evaluation_month",
    "transfer_mode",
    "transfer_source",
    "transfer_edge_count",
    "transfer_catalog_sha256",
    "prediction_schema_version",
    "matcher_implementation_sha256",
)


class MatchEngineRunnerError(RuntimeError):
    """Raised when the repository match engine cannot be executed safely."""


@dataclass(frozen=True)
class TransferEdge:
    source_skill_id: str
    target_skill_id: str
    weight: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_skill_id": self.source_skill_id,
            "target_skill_id": self.target_skill_id,
            "weight": self.weight,
        }


class _StaticRelationSession:
    """Minimal read-only session surface used by ``MatchEngine.evaluate``."""

    def __init__(self, edges: Iterable[TransferEdge]) -> None:
        self._relations = [
            SimpleNamespace(
                source_skill_id=edge.source_skill_id,
                target_skill_id=edge.target_skill_id,
                relation_type="transfer",
                weight=edge.weight,
            )
            for edge in edges
        ]

    def scalars(self, _statement: object) -> list[SimpleNamespace]:
        return list(self._relations)


_ENGINE_WEIGHTS = {
    "required_skill_coverage": 0.30,
    "optional_skill_coverage": 0.10,
    "proficiency": 0.15,
    "project_evidence": 0.15,
    "freshness": 0.10,
    "industry_experience": 0.08,
    "development_potential": 0.12,
}
_ENGINE_LEVELS = {
    "foundation": 1,
    "beginner": 1,
    "intermediate": 2,
    "advanced": 3,
    "expert": 4,
    "入门": 1,
    "初级": 1,
    "中级": 2,
    "高级": 3,
    "专家": 4,
}


def _weighted_average(
    values: list[tuple[float, float]],
    default: float = 0.0,
) -> float:
    total = sum(weight for _, weight in values)
    return (
        sum(value * weight for value, weight in values) / total
        if total
        else default
    )


def _medium_ceiling_from_skill_gaps(
    score: float,
    assessments: list[dict[str, Any]],
    *,
    hard_gate_failed: bool,
) -> float:
    if hard_gate_failed:
        return min(score, 59.0)
    total_count = len(assessments)
    missing_count = sum(1 for item in assessments if item["category"] == "missing")
    partial_without_transfer_count = sum(
        1
        for item in assessments
        if item["category"] == "partial" and not item.get("transfer_applied")
    )
    material_gap_count = missing_count + partial_without_transfer_count
    material_gap_ratio = material_gap_count / total_count if total_count else 0.0
    if (
        missing_count >= 2
        or partial_without_transfer_count >= 2
        or material_gap_ratio >= 0.25
    ):
        return min(score, 74.0)
    return score


class _StdlibMatchEngine:
    """Dependency-free equivalent of the repository's hybrid-match-1.0 core."""

    def __init__(
        self,
        edges: Iterable[TransferEdge],
        evaluation_month: str,
    ) -> None:
        self._freshness = _freshness_function(evaluation_month)
        self._transfer_map: dict[str, list[tuple[str, float]]] = {}
        for edge in edges:
            self._transfer_map.setdefault(edge.target_skill_id, []).append(
                (edge.source_skill_id, edge.weight)
            )

    @staticmethod
    def _level_ratio(user_level: object, required_level: object) -> float:
        user = _ENGINE_LEVELS.get(str(user_level or ""), 1)
        required = _ENGINE_LEVELS.get(str(required_level or "intermediate"), 2)
        return min(1.0, user / required)

    @staticmethod
    def _evidence_strength(skill: dict[str, Any]) -> float:
        evidence = float(skill.get("evidence_strength", 0.4))
        status = str(
            skill.get("review_status")
            or skill.get("verification_status")
            or skill.get("status")
            or ""
        ).lower()
        if status in {"pending", "self_reported", "unverified"}:
            return min(evidence, 0.35)
        return evidence

    def evaluate(
        self,
        profile: dict[str, Any],
        job: Any,
        version: Any,
        dataset_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        profile_skills = []
        for item in profile.get("skills", []):
            status = str(
                item.get("review_status")
                or item.get("verification_status")
                or item.get("status")
                or ""
            ).lower()
            if status not in {"rejected", "user_rejected"}:
                profile_skills.append(item)
        user_skills = {
            str(item.get("skill_id") or item.get("name") or ""): item
            for item in profile_skills
        }
        by_name = {
            str(item.get("name") or ""): item for item in profile_skills
        }

        assessments: list[dict[str, Any]] = []
        required_values: list[tuple[float, float]] = []
        optional_values: list[tuple[float, float]] = []
        proficiency_values: list[tuple[float, float]] = []
        evidence_values: list[tuple[float, float]] = []
        freshness_values: list[tuple[float, float]] = []
        hard_gate_failed = False
        transferable: list[dict[str, Any]] = []
        for requirement in version.requirements or []:
            skill_id = str(requirement["skill_id"])
            user_skill = user_skills.get(skill_id) or by_name.get(
                str(requirement.get("name") or "")
            )
            transfer_source = None
            transfer_credit = 0.0
            if user_skill is None:
                for source_id, weight in self._transfer_map.get(skill_id, []):
                    if source_id in user_skills and weight > transfer_credit:
                        transfer_source = user_skills[source_id]
                        transfer_credit = weight
            if user_skill:
                level = self._level_ratio(
                    user_skill.get("proficiency") or user_skill.get("level"),
                    requirement.get("level_required"),
                )
                evidence = self._evidence_strength(user_skill)
                fresh = self._freshness(user_skill.get("last_used"))
                satisfaction = min(
                    1.0,
                    level * (0.6 + 0.4 * evidence) * (0.85 + 0.15 * fresh),
                )
            elif transfer_source:
                level = self._level_ratio(
                    transfer_source.get("proficiency")
                    or transfer_source.get("level"),
                    requirement.get("level_required"),
                )
                evidence = self._evidence_strength(transfer_source)
                fresh = self._freshness(transfer_source.get("last_used"))
                satisfaction = min(
                    0.79,
                    level * evidence * fresh * transfer_credit,
                )
            else:
                level = evidence = fresh = satisfaction = 0.0

            if user_skill and evidence < 0.4:
                category = "insufficient_evidence"
            elif satisfaction >= 0.8:
                category = "matched"
            elif satisfaction >= 0.4:
                category = "partial"
            else:
                category = "missing"
            if transfer_source:
                transferable.append({
                    "name": requirement["name"],
                    "from_skill": transfer_source.get("name"),
                    "transfer_credit": round(transfer_credit, 2),
                    "graph_node_id": skill_id,
                })
            weight = float(requirement.get("importance", 1.0))
            target = (
                required_values
                if requirement["requirement"] == "required"
                else optional_values
            )
            target.append((satisfaction, weight))
            if user_skill:
                proficiency_values.append((level, weight))
                evidence_values.append((evidence, weight))
                freshness_values.append((fresh, weight))
            if requirement.get("hard_gate") and satisfaction < 0.4:
                hard_gate_failed = True
            assessments.append({
                "name": requirement["name"],
                "skill_id": skill_id,
                "graph_node_id": skill_id,
                "category": category,
                "satisfaction": round(satisfaction, 3),
                "transfer_applied": bool(transfer_source),
            })

        dimensions = {
            "required_skill_coverage": round(
                _weighted_average(required_values) * 100, 1
            ),
            "optional_skill_coverage": round(
                _weighted_average(optional_values, 1.0) * 100, 1
            ),
            "proficiency": round(
                _weighted_average(proficiency_values) * 100, 1
            ),
            "project_evidence": round(
                _weighted_average(evidence_values) * 100, 1
            ),
            "freshness": round(
                _weighted_average(freshness_values) * 100, 1
            ),
            "industry_experience": round(
                100.0
                if job.industry in profile.get("industries", [])
                else (40.0 if not profile.get("industries", []) else 20.0),
                1,
            ),
            "development_potential": 0.0,
        }
        missing_count = sum(
            1 for item in assessments if item["category"] == "missing"
        )
        dimensions["development_potential"] = round(
            min(
                100.0,
                45 + len(transferable) * 12 + max(0, 5 - missing_count) * 5,
            ),
            1,
        )
        raw_score = sum(
            dimensions[key] * _ENGINE_WEIGHTS[key] for key in _ENGINE_WEIGHTS
        )
        score = _medium_ceiling_from_skill_gaps(
            raw_score,
            assessments,
            hard_gate_failed=hard_gate_failed,
        )
        grouped = {
            category: [
                item for item in assessments if item["category"] == category
            ]
            for category in (
                "matched",
                "partial",
                "missing",
                "insufficient_evidence",
            )
        }
        return {
            "score": round(score, 1),
            "raw_score": round(raw_score, 1),
            "dimensions": dimensions,
            "matched_skills": grouped["matched"],
            "partial_skills": grouped["partial"],
            "missing_skills": grouped["missing"],
            "insufficient_evidence_skills": grouped["insufficient_evidence"],
            "transferable_skills": transferable,
            "hard_gate_passed": not hard_gate_failed,
            "algorithm_version": "hybrid-match-2.2-stdlib-compatible",
        }


def _canonical_json(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def transfer_catalog_sha256(edges: Iterable[TransferEdge]) -> str:
    payload = [
        edge.to_dict()
        for edge in sorted(
            edges,
            key=lambda item: (
                item.source_skill_id,
                item.target_skill_id,
                item.weight,
            ),
        )
    ]
    return hashlib.sha256(_canonical_json(payload)).hexdigest()


def dev_transfer_catalog(dataset: BenchmarkDataset) -> list[TransferEdge]:
    """Derive a frozen transfer catalogue from development Gold only.

    This is an explicitly calibrated benchmark mode. Validation and blind Gold
    are never inspected by this function.
    """

    by_pair: dict[tuple[str, str], float] = {}
    for record in dataset.records("matching_gold", "dev"):
        gold = record.get("gold")
        if not isinstance(gold, dict):
            continue
        for item in gold.get("transferable_skills") or []:
            if not isinstance(item, dict):
                continue
            source = str(item.get("from_skill_id") or "").strip()
            target = str(item.get("target_skill_id") or "").strip()
            weight = item.get("transfer_credit")
            if not source or not target:
                continue
            if isinstance(weight, bool) or not isinstance(weight, (int, float)):
                continue
            by_pair[(source, target)] = max(
                float(weight),
                by_pair.get((source, target), 0.0),
            )
    return [
        TransferEdge(source, target, weight)
        for (source, target), weight in sorted(by_pair.items())
    ]


def _job_inputs(dataset: BenchmarkDataset, split: str) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for record in dataset.records("jd_gold", split):
        gold = record.get("gold")
        if not isinstance(gold, dict):
            raise DatasetValidationError(f"JD Gold is not an object: {record.get('jd_id')}")
        job_id = str(record.get("jd_id") or "")
        requirements = []
        for item in gold.get("skills") or []:
            if not isinstance(item, dict):
                continue
            skill_id = str(item.get("skill_id") or "").strip()
            skill_name = str(item.get("skill_name") or "").strip()
            requirement = str(item.get("requirement_type") or "").strip()
            required_level = level_name(item.get("required_level"))
            if not skill_id or not skill_name or requirement not in {"required", "optional"}:
                raise DatasetValidationError(
                    f"Invalid job skill requirement in {job_id}: {item!r}"
                )
            if required_level is None:
                raise DatasetValidationError(
                    f"Invalid required_level in {job_id}: {item.get('required_level')!r}"
                )
            requirements.append({
                "skill_id": skill_id,
                "name": skill_name,
                "requirement": requirement,
                "level_required": required_level,
                "importance": float(item.get("importance") or 0.0),
                "hard_gate": bool(item.get("hard_gate")),
            })
        result[job_id] = {
            "job_id": job_id,
            "name": str(gold.get("normalized_title") or job_id),
            "industry": str(gold.get("industry") or ""),
            "requirements": requirements,
            "responsibilities": [
                str(item.get("description") or item.get("responsibility_name") or "")
                for item in gold.get("responsibilities") or []
                if isinstance(item, dict)
            ],
        }
    return result


def _resume_inputs(dataset: BenchmarkDataset, split: str) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for record in dataset.records("resume_gold", split):
        gold = record.get("gold")
        if not isinstance(gold, dict):
            raise DatasetValidationError(
                f"Resume Gold is not an object: {record.get('resume_id')}"
            )
        resume_id = str(record.get("resume_id") or "")
        skills = []
        for item in gold.get("skills") or []:
            if not isinstance(item, dict):
                continue
            proficiency = level_name(item.get("proficiency_level"))
            if proficiency is None:
                raise DatasetValidationError(
                    f"Invalid proficiency_level in {resume_id}: "
                    f"{item.get('proficiency_level')!r}"
                )
            skills.append({
                "skill_id": str(item.get("skill_id") or ""),
                "name": str(item.get("skill_name") or ""),
                "proficiency": proficiency,
                "level": proficiency,
                "years": item.get("years"),
                "last_used": item.get("last_used"),
                "evidence_strength": float(item.get("evidence_strength") or 0.0),
                "evidence_grade": item.get("evidence_grade"),
                "verification_status": item.get("verification_status"),
                "review_status": "confirmed",
                "project_id": item.get("project_id"),
                "evidence": item.get("evidence_text"),
                "evidence_items": [{
                    "project_id": item.get("project_id"),
                    "source_location": {
                        "line": item.get("evidence_line"),
                        "start": item.get("evidence_start"),
                        "end": item.get("evidence_end"),
                    },
                }],
            })
        result[resume_id] = {
            "resume_id": resume_id,
            "skills": skills,
            "projects": list(gold.get("projects") or []),
            "industries": list(gold.get("industries") or []),
        }
    return result


def _load_system_transfer_catalog() -> list[TransferEdge]:
    try:
        from sqlalchemy import select

        from app.db.session import SessionLocal
        from app.domain.career_path.models import SkillRelation
    except ModuleNotFoundError as error:
        raise MatchEngineRunnerError(
            "Running the repository MatchEngine requires backend dependencies. "
            "Install them with: python -m pip install -r requirements.txt"
        ) from error

    with SessionLocal() as session:
        relations = list(session.scalars(
            select(SkillRelation).where(SkillRelation.relation_type == "transfer")
        ))
    return [
        TransferEdge(
            source_skill_id=str(item.source_skill_id),
            target_skill_id=str(item.target_skill_id),
            weight=float(item.weight),
        )
        for item in relations
    ]


def _freshness_function(evaluation_month: str):
    try:
        year, month = (int(value) for value in evaluation_month.split("-", 1))
        if not 1 <= month <= 12:
            raise ValueError
    except (TypeError, ValueError) as error:
        raise MatchEngineRunnerError(
            f"evaluation_month must use YYYY-MM, got {evaluation_month!r}"
        ) from error

    def freshness(last_used: str | None) -> float:
        if not last_used:
            return 0.55
        try:
            used_year, used_month = (int(value) for value in last_used[:7].split("-"))
            months = max(0, (year - used_year) * 12 + month - used_month)
            return math.exp(-math.log(2) * months / 36)
        except (TypeError, ValueError):
            return 0.55

    return freshness


@contextmanager
def _loaded_match_engine(
    edges: list[TransferEdge],
    evaluation_month: str,
) -> Iterator[tuple[Any, str]]:
    try:
        from app.services.matching_diagnosis import matching_service as module
    except ModuleNotFoundError as error:
        if error.name and (
            error.name == "sqlalchemy" or error.name.startswith("sqlalchemy.")
        ):
            yield _StdlibMatchEngine(edges, evaluation_month), "stdlib_compatible"
            return
        raise

    original_freshness = module._freshness
    module._freshness = _freshness_function(evaluation_month)
    try:
        yield module.MatchEngine(_StaticRelationSession(edges)), "repository"
    finally:
        module._freshness = original_freshness


def _result_prediction(
    result: dict[str, Any],
    profile: dict[str, Any],
) -> dict[str, Any]:
    profile_name_to_id = {
        str(item.get("name") or ""): str(item.get("skill_id") or "")
        for item in profile.get("skills") or []
        if isinstance(item, dict)
    }

    def ids(field: str) -> list[str]:
        return sorted({
            str(item.get("skill_id") or item.get("graph_node_id") or "")
            for item in result.get(field) or []
            if isinstance(item, dict)
            and str(item.get("skill_id") or item.get("graph_node_id") or "")
        })

    transfers = []
    for item in result.get("transferable_skills") or []:
        if not isinstance(item, dict):
            continue
        source_name = str(item.get("from_skill") or "")
        source_id = profile_name_to_id.get(source_name, "")
        target_id = str(item.get("graph_node_id") or item.get("skill_id") or "")
        if source_id and target_id:
            transfers.append({
                "from_skill_id": source_id,
                "from_skill": source_name,
                "target_skill_id": target_id,
                "target_skill": item.get("name"),
                "transfer_credit": item.get("transfer_credit"),
            })
    return {
        "score": result.get("score"),
        "raw_score": result.get("raw_score"),
        "hard_gate_passed": result.get("hard_gate_passed"),
        "matched_skill_ids": ids("matched_skills"),
        "partial_skill_ids": ids("partial_skills"),
        "missing_skill_ids": ids("missing_skills"),
        "insufficient_evidence_ids": ids("insufficient_evidence_skills"),
        "transferable_skills": transfers,
        "dimensions": result.get("dimensions") or {},
        "algorithm_version": result.get("algorithm_version"),
    }


def _load_prediction_checkpoint(
    path: Path,
) -> tuple[set[str], set[str], list[dict[str, Any]]]:
    """Return all IDs, successful IDs, and records safe to retain on resume."""

    if not path.is_file():
        return set(), set(), []
    identifiers: set[str] = set()
    completed: set[str] = set()
    retained: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                raise DatasetValidationError(
                    f"Invalid checkpoint {path}:{line_number}: {error}"
                ) from error
            identifier = str(value.get("case_id") or "") if isinstance(value, dict) else ""
            if not identifier:
                raise DatasetValidationError(
                    f"Checkpoint is missing case_id: {path}:{line_number}"
                )
            if identifier in identifiers:
                raise DatasetValidationError(f"Duplicate checkpoint case_id: {identifier}")
            identifiers.add(identifier)
            if not value.get("error") and _valid_checkpoint_prediction(
                value.get("prediction")
            ):
                completed.add(identifier)
                retained.append(value)
    return identifiers, completed, retained


def _valid_checkpoint_prediction(value: object) -> bool:
    """Return whether a checkpoint contains a complete matcher prediction."""

    if not isinstance(value, dict):
        return False
    score = value.get("score")
    if (
        not isinstance(score, (int, float))
        or isinstance(score, bool)
        or not math.isfinite(float(score))
        or not 0.0 <= float(score) <= 100.0
    ):
        return False
    if not isinstance(value.get("hard_gate_passed"), bool):
        return False
    for field in (
        "matched_skill_ids",
        "partial_skill_ids",
        "missing_skill_ids",
        "insufficient_evidence_ids",
        "transferable_skills",
    ):
        if not isinstance(value.get(field), list):
            return False
    return True


def _rewrite_prediction_checkpoint(
    path: Path,
    records: Iterable[dict[str, Any]],
) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            for record in records:
                stream.write(
                    json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
                )
        temporary.replace(path)
    except OSError as error:
        raise MatchEngineRunnerError(
            f"Cannot rewrite matcher checkpoint {path}: {error}"
        ) from error
    finally:
        if temporary.exists():
            temporary.unlink(missing_ok=True)


def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise DatasetValidationError(
            f"Cannot read matcher checkpoint {path}: {error}"
        ) from error
    if not isinstance(value, dict):
        raise DatasetValidationError(
            f"Matcher checkpoint must contain a JSON object: {path}"
        )
    return value


def _resume_contract(
    dataset: BenchmarkDataset,
    *,
    split: str,
    evaluation_month: str,
    transfer_mode: str,
    transfer_source: str,
    edges: list[TransferEdge],
) -> dict[str, Any]:
    return {
        "runner": "repository_match_engine",
        "dataset_id": dataset.dataset_id,
        "dataset_sha256": dataset.dataset_sha256,
        "split": split,
        "evaluation_month": evaluation_month,
        "transfer_mode": transfer_mode,
        "transfer_source": transfer_source,
        "transfer_edge_count": len(edges),
        "transfer_catalog_sha256": transfer_catalog_sha256(edges),
        "prediction_schema_version": MATCHER_PREDICTION_SCHEMA_VERSION,
        "matcher_implementation_sha256": _matcher_implementation_sha256(),
    }


def _matcher_implementation_sha256() -> str:
    """Fingerprint both the compatibility runner and repository matcher code."""

    runner_path = Path(__file__).resolve()
    matcher_path = (
        runner_path.parents[1]
        / "services"
        / "matching_diagnosis"
        / "matching_service.py"
    )
    digest = hashlib.sha256()
    for path in (runner_path, matcher_path):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        if path.is_file():
            digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _validate_resume_contract(
    existing: dict[str, Any],
    expected: dict[str, Any],
    *,
    source: Path,
) -> None:
    mismatches = [
        field
        for field in _RESUME_CONTRACT_FIELDS
        if existing.get(field) != expected.get(field)
    ]
    if mismatches:
        details = ", ".join(
            f"{field}={existing.get(field)!r} (expected {expected.get(field)!r})"
            for field in mismatches
        )
        raise MatchEngineRunnerError(
            "Cannot resume matcher predictions produced with a different run "
            f"configuration ({source}): {details}"
        )


def collect_match_engine_predictions(
    dataset: BenchmarkDataset,
    output_directory: str | Path,
    *,
    split: str,
    transfer_mode: str = "system",
    evaluation_month: str = "2026-08",
    resume: bool = True,
) -> dict[str, Any]:
    """Run the current repository matcher on Gold-structured inputs.

    This is an algorithm-isolation track, not an end-to-end extraction score.
    It never reads matching labels or matching status Gold while generating a
    prediction. ``dev_calibrated`` is the one explicit exception for transfer
    catalogue calibration, and it reads development transfer annotations only.
    """

    if transfer_mode not in TRANSFER_MODES:
        raise MatchEngineRunnerError(
            f"Unsupported transfer_mode {transfer_mode!r}; expected {sorted(TRANSFER_MODES)}"
        )
    if split not in {"dev", "validation", "blind_test"}:
        raise DatasetValidationError(f"Unsupported split: {split}")
    # Validate the frozen clock before creating checkpoint artifacts.
    _freshness_function(evaluation_month)

    if transfer_mode == "none":
        edges: list[TransferEdge] = []
        transfer_source = "empty_catalog"
    elif transfer_mode == "dev_calibrated":
        edges = dev_transfer_catalog(dataset)
        transfer_source = "development_gold_transfer_annotations"
    else:
        edges = _load_system_transfer_catalog()
        transfer_source = "repository_skill_relations"

    jobs = _job_inputs(dataset, split)
    resumes = _resume_inputs(dataset, split)
    pairs = dataset.public_pair_manifest(split)
    output_root = Path(output_directory).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    prediction_path = output_root / "matching_predictions.jsonl"
    contract_path = output_root / "matching_run_contract.json"
    contract = _resume_contract(
        dataset,
        split=split,
        evaluation_month=evaluation_month,
        transfer_mode=transfer_mode,
        transfer_source=transfer_source,
        edges=edges,
    )
    if prediction_path.exists() and not resume:
        raise MatchEngineRunnerError(
            f"Prediction file already exists; use resume mode or choose a new directory: "
            f"{prediction_path}"
        )
    existing_contract: dict[str, Any] | None = None
    if prediction_path.exists():
        if not contract_path.is_file():
            raise MatchEngineRunnerError(
                "Cannot safely resume matcher predictions without their run contract; "
                f"choose a new output directory: {contract_path}"
            )
        existing_contract = _read_json_object(contract_path)
        _validate_resume_contract(
            existing_contract,
            contract,
            source=contract_path,
        )
    elif contract_path.is_file() and resume:
        existing_contract = _read_json_object(contract_path)
        _validate_resume_contract(
            existing_contract,
            contract,
            source=contract_path,
        )
    if resume:
        checkpoint_ids, completed, retained_records = _load_prediction_checkpoint(
            prediction_path
        )
    else:
        checkpoint_ids, completed, retained_records = set(), set(), []
    expected_case_ids = {str(pair["case_id"]) for pair in pairs}
    unknown_case_ids = sorted(checkpoint_ids - expected_case_ids)
    if unknown_case_ids:
        raise DatasetValidationError(
            "Matcher checkpoint contains case IDs outside the selected split: "
            + ", ".join(unknown_case_ids[:5])
        )

    retried_failures = len(checkpoint_ids - completed)
    written = failed = 0
    engine_backend = "unknown"
    with _loaded_match_engine(edges, evaluation_month) as loaded:
        engine, engine_backend = loaded
        if existing_contract is not None:
            previous_backend = existing_contract.get("engine_backend")
            if previous_backend != engine_backend:
                raise MatchEngineRunnerError(
                    "Cannot resume matcher predictions with a different engine "
                    f"backend ({contract_path}): engine_backend={previous_backend!r} "
                    f"(expected {engine_backend!r})"
                )
        persisted_contract = {**contract, "engine_backend": engine_backend}
        contract_path.write_text(
            json.dumps(
                persisted_contract,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        if retried_failures:
            _rewrite_prediction_checkpoint(prediction_path, retained_records)
        file_mode = "a" if prediction_path.exists() else "w"
        with prediction_path.open(file_mode, encoding="utf-8") as stream:
            for pair in pairs:
                case_id = pair["case_id"]
                if case_id in completed:
                    continue
                started = perf_counter()
                try:
                    job_payload = jobs[pair["job_id"]]
                    resume_payload = resumes[pair["resume_id"]]
                    job = SimpleNamespace(
                        id=pair["job_id"],
                        name=job_payload["name"],
                        industry=job_payload["industry"],
                    )
                    version = SimpleNamespace(
                        id=pair["job_version_id"],
                        job_id=pair["job_id"],
                        requirements=job_payload["requirements"],
                        responsibilities=job_payload["responsibilities"],
                    )
                    result = engine.evaluate(resume_payload, job, version)
                    record = {
                        "case_id": case_id,
                        "prediction": _result_prediction(result, resume_payload),
                        "latency_ms": round((perf_counter() - started) * 1000, 3),
                    }
                    written += 1
                except Exception as error:  # keep failed cases in the scoring denominator
                    record = {
                        "case_id": case_id,
                        "error": f"{type(error).__name__}: {error}",
                        "latency_ms": round((perf_counter() - started) * 1000, 3),
                    }
                    failed += 1
                stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
                stream.flush()

    metadata = {
        "runner": "repository_match_engine",
        "track": "matching_algorithm_isolation",
        "input_mode": "gold_structured_job_and_resume",
        "dataset_id": dataset.dataset_id,
        "dataset_sha256": dataset.dataset_sha256,
        "split": split,
        "case_count": len(pairs),
        "previously_completed": len(completed),
        "retried_failures": retried_failures,
        "written": written,
        "failed": failed,
        "evaluation_month": evaluation_month,
        "transfer_mode": transfer_mode,
        "transfer_source": transfer_source,
        "transfer_edge_count": len(edges),
        "transfer_catalog_sha256": contract["transfer_catalog_sha256"],
        "resume_contract": str(contract_path),
        "engine_backend": engine_backend,
        "calibration_warning": (
            "Transfer edges were calibrated from development Gold only; report this "
            "result separately from the unmodified system baseline."
            if transfer_mode == "dev_calibrated"
            else None
        ),
        "interpretation_warning": (
            "This is a rule-compatible synthetic benchmark using Gold-structured "
            "inputs. It is not evidence of real-world hiring generalization."
        ),
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }
    (output_root / "matching_run_metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return metadata
