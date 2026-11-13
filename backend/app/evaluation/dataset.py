from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable


REQUIRED_FILES = (
    "manifest.json",
    "jd_inputs_120.jsonl",
    "jd_gold_120.jsonl",
    "resume_inputs_360.jsonl",
    "resume_gold_360.jsonl",
    "matching_gold_720.jsonl",
    "skill_catalog.json",
    "role_prototypes_20.json",
)
ALLOWED_SPLITS = {"dev", "validation", "blind_test"}
ALLOWED_LABELS = {"high", "medium", "low"}


class DatasetValidationError(ValueError):
    """Raised when a benchmark package is incomplete, inconsistent, or altered."""


def _duplicate_key_guard(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise DatasetValidationError(f"JSON contains duplicate key: {key}")
        value[key] = item
    return value


def _load_json(path: Path) -> Any:
    try:
        return json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_duplicate_key_guard,
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise DatasetValidationError(f"Cannot read JSON {path}: {error}") from error


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, start=1):
                if not line.strip():
                    continue
                try:
                    value = json.loads(line, object_pairs_hook=_duplicate_key_guard)
                except json.JSONDecodeError as error:
                    raise DatasetValidationError(
                        f"Invalid JSONL {path}:{line_number}: {error}"
                    ) from error
                if not isinstance(value, dict):
                    raise DatasetValidationError(
                        f"JSONL record must be an object: {path}:{line_number}"
                    )
                records.append(value)
    except (OSError, UnicodeError) as error:
        raise DatasetValidationError(f"Cannot read JSONL {path}: {error}") from error
    return records


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _is_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def _dataset_sha256(file_hashes: dict[str, str]) -> str:
    payload = "\n".join(
        f"{filename}:{file_hashes[filename]}" for filename in sorted(file_hashes)
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _manifest_file_path(dataset_root: Path, filename: object) -> Path:
    raw = str(filename or "").strip()
    if not raw:
        raise DatasetValidationError("Manifest contains an empty filename")
    candidate = (dataset_root / raw).resolve()
    try:
        candidate.relative_to(dataset_root)
    except ValueError as error:
        raise DatasetValidationError(
            f"Manifest file path escapes the dataset directory: {raw}"
        ) from error
    return candidate


def _index_unique(
    records: Iterable[dict[str, Any]],
    key: str,
    label: str,
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for record in records:
        identifier = str(record.get(key) or "")
        if not identifier:
            raise DatasetValidationError(f"{label} record is missing {key}")
        if identifier in result:
            raise DatasetValidationError(f"Duplicate {label} {key}: {identifier}")
        result[identifier] = record
    return result


def _split_counts(records: Iterable[dict[str, Any]]) -> dict[str, int]:
    counts = {split: 0 for split in sorted(ALLOWED_SPLITS)}
    for record in records:
        split = str(record.get("split") or "")
        if split not in ALLOWED_SPLITS:
            raise DatasetValidationError(f"Unsupported split: {split or '<missing>'}")
        counts[split] += 1
    return counts


@dataclass(frozen=True)
class BenchmarkDataset:
    root: Path
    manifest: dict[str, Any]
    jd_inputs: tuple[dict[str, Any], ...]
    jd_gold: tuple[dict[str, Any], ...]
    resume_inputs: tuple[dict[str, Any], ...]
    resume_gold: tuple[dict[str, Any], ...]
    matching_gold: tuple[dict[str, Any], ...]
    skill_catalog: tuple[dict[str, Any], ...]
    role_prototypes: tuple[dict[str, Any], ...]
    warnings: tuple[str, ...] = ()

    @classmethod
    def load(
        cls,
        root: str | Path,
        *,
        verify_hashes: bool = True,
    ) -> "BenchmarkDataset":
        dataset_root = Path(root).expanduser().resolve()
        missing = [name for name in REQUIRED_FILES if not (dataset_root / name).is_file()]
        if missing:
            raise DatasetValidationError(
                f"Dataset directory is missing required files: {', '.join(missing)}"
            )

        manifest = _load_json(dataset_root / "manifest.json")
        if not isinstance(manifest, dict):
            raise DatasetValidationError("manifest.json must contain an object")
        expected_dataset_hash = manifest.get("dataset_sha256")
        if not _is_sha256(expected_dataset_hash):
            raise DatasetValidationError(
                "manifest.json has a missing or invalid dataset_sha256"
            )
        expected_hashes = manifest.get("file_sha256")
        if not isinstance(expected_hashes, dict) or not expected_hashes:
            raise DatasetValidationError("manifest.json has no file_sha256 map")
        required_hashed_files = set(REQUIRED_FILES) - {"manifest.json"}
        missing_hashes = sorted(required_hashed_files - set(expected_hashes))
        if missing_hashes:
            raise DatasetValidationError(
                "manifest.json is missing required file hashes: "
                + ", ".join(missing_hashes)
            )
        normalized_hashes: dict[str, str] = {}
        for filename, expected in expected_hashes.items():
            if verify_hashes:
                path = _manifest_file_path(dataset_root, filename)
                if not path.is_file():
                    raise DatasetValidationError(
                        f"Manifest references a missing file: {filename}"
                    )
            expected_text = str(expected)
            if not _is_sha256(expected_text):
                raise DatasetValidationError(
                    f"Manifest has an invalid SHA-256 for {filename}: {expected}"
                )
            normalized_hashes[str(filename)] = expected_text
            if verify_hashes:
                actual = sha256_file(path)
                if actual != expected_text:
                    raise DatasetValidationError(
                        f"SHA-256 mismatch for {filename}: expected {expected}, got {actual}"
                    )
        actual_dataset_hash = _dataset_sha256(normalized_hashes)
        if actual_dataset_hash != expected_dataset_hash:
            raise DatasetValidationError(
                "Dataset SHA-256 mismatch: "
                f"expected {expected_dataset_hash}, got {actual_dataset_hash}"
            )

        dataset = cls(
            root=dataset_root,
            manifest=manifest,
            jd_inputs=tuple(_load_jsonl(dataset_root / "jd_inputs_120.jsonl")),
            jd_gold=tuple(_load_jsonl(dataset_root / "jd_gold_120.jsonl")),
            resume_inputs=tuple(_load_jsonl(dataset_root / "resume_inputs_360.jsonl")),
            resume_gold=tuple(_load_jsonl(dataset_root / "resume_gold_360.jsonl")),
            matching_gold=tuple(_load_jsonl(dataset_root / "matching_gold_720.jsonl")),
            skill_catalog=tuple(_load_json(dataset_root / "skill_catalog.json")),
            role_prototypes=tuple(_load_json(dataset_root / "role_prototypes_20.json")),
        )
        return dataset._validated()

    @property
    def dataset_id(self) -> str:
        return str(self.manifest.get("dataset_id") or "")

    @property
    def dataset_sha256(self) -> str:
        return str(self.manifest.get("dataset_sha256") or "")

    def records(self, kind: str, split: str) -> list[dict[str, Any]]:
        if split not in ALLOWED_SPLITS:
            raise DatasetValidationError(f"Unsupported split: {split}")
        source = {
            "jd_inputs": self.jd_inputs,
            "jd_gold": self.jd_gold,
            "resume_inputs": self.resume_inputs,
            "resume_gold": self.resume_gold,
            "matching_gold": self.matching_gold,
        }.get(kind)
        if source is None:
            raise DatasetValidationError(f"Unsupported dataset record kind: {kind}")
        return [record for record in source if record.get("split") == split]

    def public_pair_manifest(self, split: str) -> list[dict[str, str]]:
        """Return only identifiers needed to execute matching, never Gold labels."""
        return [
            {
                "case_id": str(record["case_id"]),
                "job_id": str(record["job_id"]),
                "job_version_id": str(record["job_version_id"]),
                "resume_id": str(record["resume_id"]),
                "split": str(record["split"]),
            }
            for record in self.records("matching_gold", split)
        ]

    def summary(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "dataset_version": self.manifest.get("dataset_version"),
            "dataset_sha256": self.dataset_sha256,
            "counts": {
                "jobs": len(self.jd_inputs),
                "resumes": len(self.resume_inputs),
                "matching_cases": len(self.matching_gold),
                "skills": len(self.skill_catalog),
                "role_prototypes": len(self.role_prototypes),
            },
            "splits": {
                "jobs": _split_counts(self.jd_inputs),
                "resumes": _split_counts(self.resume_inputs),
                "matching_cases": _split_counts(self.matching_gold),
            },
            "warnings": list(self.warnings),
        }

    def _validated(self) -> "BenchmarkDataset":
        warnings: list[str] = []
        if not self.dataset_id:
            raise DatasetValidationError("manifest.json is missing dataset_id")
        if not isinstance(self.skill_catalog, tuple) or not all(
            isinstance(item, dict) for item in self.skill_catalog
        ):
            raise DatasetValidationError("skill_catalog.json must be an array of objects")
        if not isinstance(self.role_prototypes, tuple) or not all(
            isinstance(item, dict) for item in self.role_prototypes
        ):
            raise DatasetValidationError("role_prototypes_20.json must be an array of objects")

        jd_inputs = _index_unique(self.jd_inputs, "jd_id", "JD input")
        jd_gold = _index_unique(self.jd_gold, "jd_id", "JD Gold")
        resume_inputs = _index_unique(self.resume_inputs, "resume_id", "resume input")
        resume_gold = _index_unique(self.resume_gold, "resume_id", "resume Gold")
        cases = _index_unique(self.matching_gold, "case_id", "matching case")
        skill_catalog = _index_unique(self.skill_catalog, "skill_id", "skill catalog")
        catalog_skill_ids = set(skill_catalog)

        if set(jd_inputs) != set(jd_gold):
            raise DatasetValidationError("JD inputs and JD Gold IDs do not match")
        if set(resume_inputs) != set(resume_gold):
            raise DatasetValidationError("Resume inputs and Resume Gold IDs do not match")

        for identifier, record in jd_inputs.items():
            if record.get("split") != jd_gold[identifier].get("split"):
                raise DatasetValidationError(f"JD split mismatch: {identifier}")
            raw_text = str(record.get("raw_text") or "")
            if not raw_text.strip():
                raise DatasetValidationError(f"JD input has empty raw_text: {identifier}")
            actual_raw_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
            if record.get("raw_hash") != actual_raw_hash:
                raise DatasetValidationError(f"JD raw_hash mismatch: {identifier}")
        for identifier, record in resume_inputs.items():
            if record.get("split") != resume_gold[identifier].get("split"):
                raise DatasetValidationError(f"Resume split mismatch: {identifier}")
            raw_text = str(record.get("raw_text") or "")
            if not raw_text.strip():
                raise DatasetValidationError(f"Resume input has empty raw_text: {identifier}")
            actual_raw_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
            if record.get("raw_hash") != actual_raw_hash:
                raise DatasetValidationError(f"Resume raw_hash mismatch: {identifier}")

        job_skill_ids: dict[str, set[str]] = {}
        job_hard_gate_ids: dict[str, set[str]] = {}
        for identifier, record in jd_gold.items():
            gold = record.get("gold")
            if not isinstance(gold, dict):
                raise DatasetValidationError(f"JD Gold payload must be an object: {identifier}")
            skills = gold.get("skills")
            responsibilities = gold.get("responsibilities")
            if not isinstance(skills, list) or not isinstance(responsibilities, list):
                raise DatasetValidationError(
                    f"JD Gold skills/responsibilities must be arrays: {identifier}"
                )
            seen_skills: set[str] = set()
            hard_gate_skills: set[str] = set()
            for skill in skills:
                if not isinstance(skill, dict):
                    raise DatasetValidationError(f"Invalid JD skill object: {identifier}")
                skill_id = str(skill.get("skill_id") or "")
                if skill_id not in catalog_skill_ids:
                    raise DatasetValidationError(
                        f"JD {identifier} references unknown skill_id: {skill_id or '<missing>'}"
                    )
                if skill_id in seen_skills:
                    raise DatasetValidationError(
                        f"JD {identifier} contains duplicate skill_id: {skill_id}"
                    )
                seen_skills.add(skill_id)
                if skill.get("hard_gate") is True:
                    hard_gate_skills.add(skill_id)
            for responsibility in responsibilities:
                if not isinstance(responsibility, dict):
                    raise DatasetValidationError(
                        f"Invalid JD responsibility object: {identifier}"
                    )
                linked = responsibility.get("linked_skill_ids") or []
                if not isinstance(linked, list) or not set(map(str, linked)) <= seen_skills:
                    raise DatasetValidationError(
                        f"JD {identifier} responsibility has invalid linked_skill_ids"
                    )
            job_skill_ids[identifier] = seen_skills
            job_hard_gate_ids[identifier] = hard_gate_skills

        resume_skill_ids: dict[str, set[str]] = {}
        for identifier, record in resume_gold.items():
            gold = record.get("gold")
            if not isinstance(gold, dict):
                raise DatasetValidationError(
                    f"Resume Gold payload must be an object: {identifier}"
                )
            skills = gold.get("skills")
            projects = gold.get("projects")
            if not isinstance(skills, list) or not isinstance(projects, list):
                raise DatasetValidationError(
                    f"Resume Gold skills/projects must be arrays: {identifier}"
                )
            seen_skills: set[str] = set()
            for skill in skills:
                if not isinstance(skill, dict):
                    raise DatasetValidationError(f"Invalid resume skill object: {identifier}")
                skill_id = str(skill.get("skill_id") or "")
                if skill_id not in catalog_skill_ids:
                    raise DatasetValidationError(
                        f"Resume {identifier} references unknown skill_id: {skill_id or '<missing>'}"
                    )
                if skill_id in seen_skills:
                    raise DatasetValidationError(
                        f"Resume {identifier} contains duplicate skill_id: {skill_id}"
                    )
                seen_skills.add(skill_id)
            project_ids: set[str] = set()
            for project in projects:
                if not isinstance(project, dict):
                    raise DatasetValidationError(f"Invalid resume project object: {identifier}")
                project_id = str(project.get("project_id") or "")
                if not project_id or project_id in project_ids:
                    raise DatasetValidationError(
                        f"Resume {identifier} has missing/duplicate project_id: {project_id}"
                    )
                project_ids.add(project_id)
                linked = project.get("linked_skill_ids") or []
                if not isinstance(linked, list) or not set(map(str, linked)) <= seen_skills:
                    raise DatasetValidationError(
                        f"Resume {identifier} project has invalid linked_skill_ids"
                    )
            for skill in skills:
                project_id = str(skill.get("project_id") or "")
                if project_id and project_id not in project_ids:
                    raise DatasetValidationError(
                        f"Resume {identifier} skill references unknown project_id: {project_id}"
                    )
            resume_skill_ids[identifier] = seen_skills

        label_counts = {label: 0 for label in sorted(ALLOWED_LABELS)}
        version_to_job: dict[str, str] = {}
        job_versions: dict[str, set[str]] = {}
        matching_pairs: dict[tuple[str, str], str] = {}
        covered_resume_ids: set[str] = set()
        for case_id, record in cases.items():
            job_id = str(record.get("job_id") or "")
            resume_id = str(record.get("resume_id") or "")
            if job_id not in jd_inputs:
                raise DatasetValidationError(f"Matching case {case_id} has unknown job_id")
            if resume_id not in resume_inputs:
                raise DatasetValidationError(f"Matching case {case_id} has unknown resume_id")
            split = record.get("split")
            if split != jd_inputs[job_id].get("split"):
                raise DatasetValidationError(f"Matching/JD split mismatch: {case_id}")
            if split != resume_inputs[resume_id].get("split"):
                raise DatasetValidationError(f"Matching/resume split mismatch: {case_id}")
            job_version_id = str(record.get("job_version_id") or "").strip()
            if not job_version_id:
                raise DatasetValidationError(
                    f"Matching case {case_id} is missing job_version_id"
                )
            pair = (job_version_id, resume_id)
            previous_case = matching_pairs.get(pair)
            if previous_case is not None:
                raise DatasetValidationError(
                    "Duplicate matching pair "
                    f"(job_version_id={job_version_id}, resume_id={resume_id}): "
                    f"{previous_case}, {case_id}"
                )
            matching_pairs[pair] = case_id
            covered_resume_ids.add(resume_id)
            previous_job = version_to_job.setdefault(job_version_id, job_id)
            if previous_job != job_id:
                raise DatasetValidationError(
                    f"job_version_id {job_version_id} is shared by multiple jobs"
                )
            job_versions.setdefault(job_id, set()).add(job_version_id)
            gold = record.get("gold")
            label = gold.get("label") if isinstance(gold, dict) else None
            if label not in ALLOWED_LABELS:
                raise DatasetValidationError(f"Invalid matching label for {case_id}: {label}")
            if gold.get("hard_gate_passed") is False and label != "low":
                raise DatasetValidationError(
                    f"Matching case {case_id} must be low when hard_gate_passed is false"
                )
            label_counts[str(label)] += 1
            status_fields = (
                "matched_skill_ids",
                "partial_skill_ids",
                "missing_skill_ids",
                "insufficient_evidence_ids",
            )
            status_sets: list[set[str]] = []
            for field in status_fields:
                values = gold.get(field) if isinstance(gold, dict) else None
                if not isinstance(values, list) or any(
                    not isinstance(value, str) or not value for value in values
                ):
                    raise DatasetValidationError(
                        f"Matching case {case_id} has invalid {field}"
                    )
                value_set = set(values)
                if len(value_set) != len(values):
                    raise DatasetValidationError(
                        f"Matching case {case_id} has duplicate values in {field}"
                    )
                if not value_set <= catalog_skill_ids:
                    raise DatasetValidationError(
                        f"Matching case {case_id} has unknown skill IDs in {field}"
                    )
                status_sets.append(value_set)
            for index, left in enumerate(status_sets):
                for right in status_sets[index + 1 :]:
                    if left & right:
                        raise DatasetValidationError(
                            f"Matching skill statuses overlap: {case_id}"
                        )
            status_union = set().union(*status_sets)
            if status_union != job_skill_ids[job_id]:
                raise DatasetValidationError(
                    f"Matching skill statuses do not cover job requirements: {case_id}"
                )
            gate_passed = gold.get("hard_gate_passed")
            hard_gate_missing = job_hard_gate_ids[job_id] & status_sets[2]
            hard_gate_unmet = job_hard_gate_ids[job_id] & (
                status_sets[2] | status_sets[3]
            )
            if (
                not isinstance(gate_passed, bool)
                or (hard_gate_missing and gate_passed)
                or (not gate_passed and not hard_gate_unmet)
            ):
                raise DatasetValidationError(
                    f"Matching hard-gate Gold is inconsistent: {case_id}"
                )
            transferable = gold.get("transferable_skills")
            if not isinstance(transferable, list):
                raise DatasetValidationError(
                    f"Matching case {case_id} has invalid transferable_skills"
                )
            seen_transfer_relations: set[tuple[str, str]] = set()
            for relation in transferable:
                if not isinstance(relation, dict):
                    raise DatasetValidationError(
                        f"Matching case {case_id} has invalid transfer relation"
                    )
                source = str(relation.get("from_skill_id") or "")
                target = str(relation.get("target_skill_id") or "")
                if source not in catalog_skill_ids or target not in catalog_skill_ids:
                    raise DatasetValidationError(
                        f"Matching case {case_id} transfer relation has unknown skill ID"
                    )
                relation_key = (source, target)
                if relation_key in seen_transfer_relations:
                    raise DatasetValidationError(
                        f"Matching case {case_id} has duplicate transfer relation"
                    )
                seen_transfer_relations.add(relation_key)
                if source not in resume_skill_ids[resume_id]:
                    raise DatasetValidationError(
                        f"Matching case {case_id} transfer source is not in the resume"
                    )
                if target not in job_skill_ids[job_id]:
                    raise DatasetValidationError(
                        f"Matching case {case_id} transfer target is not in the job"
                    )
                credit = relation.get("transfer_credit")
                if (
                    isinstance(credit, bool)
                    or not isinstance(credit, (int, float))
                    or not 0 <= credit <= 1
                    or not math.isfinite(credit)
                ):
                    raise DatasetValidationError(
                        f"Matching case {case_id} has invalid transfer_credit"
                    )

        if set(job_versions) != set(jd_inputs):
            missing_jobs = sorted(set(jd_inputs) - set(job_versions))
            raise DatasetValidationError(
                "Matching cases do not cover every benchmark job: "
                + ", ".join(missing_jobs[:5])
            )
        if any(len(versions) != 1 for versions in job_versions.values()):
            raise DatasetValidationError(
                "Each benchmark job must use exactly one job_version_id"
            )
        if covered_resume_ids != set(resume_inputs):
            missing_resumes = sorted(set(resume_inputs) - covered_resume_ids)
            raise DatasetValidationError(
                "Matching cases do not cover every benchmark resume: "
                + ", ".join(missing_resumes[:5])
            )

        expected_counts = self.manifest.get("counts") or {}
        actual_counts = {
            "role_prototypes": len(self.role_prototypes),
            "jobs": len(self.jd_inputs),
            "job_requirements": sum(
                len((record.get("gold") or {}).get("skills") or [])
                for record in self.jd_gold
            ),
            "job_responsibilities": sum(
                len((record.get("gold") or {}).get("responsibilities") or [])
                for record in self.jd_gold
            ),
            "resumes": len(self.resume_inputs),
            "resume_skills": sum(
                len((record.get("gold") or {}).get("skills") or [])
                for record in self.resume_gold
            ),
            "resume_projects": sum(
                len((record.get("gold") or {}).get("projects") or [])
                for record in self.resume_gold
            ),
            "matching_cases": len(self.matching_gold),
        }
        for key, actual in actual_counts.items():
            expected = expected_counts.get(key)
            if expected is not None and expected != actual:
                raise DatasetValidationError(
                    f"Manifest count mismatch for {key}: expected {expected}, got {actual}"
                )

        expected_splits = self.manifest.get("splits") or {}
        actual_splits = {
            "jobs": _split_counts(self.jd_inputs),
            "resumes": _split_counts(self.resume_inputs),
            "matching_cases": _split_counts(self.matching_gold),
        }
        for group, counts in actual_splits.items():
            expected = expected_splits.get(group)
            if expected is not None and expected != counts:
                raise DatasetValidationError(
                    f"Manifest split mismatch for {group}: expected {expected}, got {counts}"
                )
        if self.manifest.get("labels") not in (None, label_counts):
            raise DatasetValidationError(
                f"Manifest label counts do not match data: {label_counts}"
            )

        annotation_notice = str(self.manifest.get("annotation_notice") or "")
        if "two" in annotation_notice.lower() or "双" in annotation_notice:
            warnings.append(
                "Matching labels are synthetic draft Gold and still require independent double review."
            )
        return BenchmarkDataset(
            root=self.root,
            manifest=self.manifest,
            jd_inputs=self.jd_inputs,
            jd_gold=self.jd_gold,
            resume_inputs=self.resume_inputs,
            resume_gold=self.resume_gold,
            matching_gold=self.matching_gold,
            skill_catalog=self.skill_catalog,
            role_prototypes=self.role_prototypes,
            warnings=tuple(warnings),
        )
