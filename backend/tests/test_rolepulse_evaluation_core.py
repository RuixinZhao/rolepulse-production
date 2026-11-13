from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.evaluation.dataset import BenchmarkDataset, DatasetValidationError
from app.evaluation.metrics import (
    Counts,
    classification_metrics,
    derive_match_label,
    match_responsibilities,
)
from app.evaluation.normalize import (
    SkillResolver,
    level_number,
    normalize_key,
    normalize_title,
)
from app.evaluation.runner import EvaluationConfig, score_jd, score_matching, score_resume


def _jsonl(records: list[dict]) -> str:
    return "".join(
        json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        for record in records
    )


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _dataset_sha256(file_hashes: dict[str, str]) -> str:
    payload = "\n".join(
        f"{filename}:{file_hashes[filename]}" for filename in sorted(file_hashes)
    )
    return _sha256_text(payload)


def _minimal_package_records() -> dict[str, object]:
    jd_text = "岗位：测试工程师\n职责：完成自动化测试\n要求：C++"
    resume_text = "姓名：测试候选人\n技能：C++\n项目：自动化测试平台"
    return {
        "jd_inputs_120.jsonl": [
            {
                "jd_id": "JOB-1",
                "raw_text": jd_text,
                "raw_hash": _sha256_text(jd_text),
                "split": "dev",
            }
        ],
        "jd_gold_120.jsonl": [
            {
                "jd_id": "JOB-1",
                "split": "dev",
                "gold": {
                    "normalized_title": "测试工程师",
                    "skills": [
                        {
                            "skill_id": "skill-cpp",
                            "requirement_type": "required",
                            "hard_gate": True,
                        }
                    ],
                    "responsibilities": [
                        {
                            "description": "完成自动化测试",
                            "linked_skill_ids": ["skill-cpp"],
                        }
                    ],
                },
            }
        ],
        "resume_inputs_360.jsonl": [
            {
                "resume_id": "RES-1",
                "raw_text": resume_text,
                "raw_hash": _sha256_text(resume_text),
                "split": "dev",
            }
        ],
        "resume_gold_360.jsonl": [
            {
                "resume_id": "RES-1",
                "split": "dev",
                "gold": {
                    "skills": [
                        {
                            "skill_id": "skill-cpp",
                            "project_id": "PROJECT-1",
                            "proficiency_level": 3,
                        }
                    ],
                    "projects": [
                        {
                            "project_id": "PROJECT-1",
                            "project_name": "自动化测试平台",
                            "linked_skill_ids": ["skill-cpp"],
                        }
                    ],
                },
            }
        ],
        "matching_gold_720.jsonl": [
            {
                "case_id": "CASE-1",
                "job_id": "JOB-1",
                "job_version_id": "JOB-1-V1",
                "resume_id": "RES-1",
                "split": "dev",
                "gold": {
                    "label": "high",
                    "hard_gate_passed": True,
                    "matched_skill_ids": ["skill-cpp"],
                    "partial_skill_ids": [],
                    "missing_skill_ids": [],
                    "insufficient_evidence_ids": [],
                    "transferable_skills": [],
                },
            }
        ],
        "skill_catalog.json": [
            {
                "skill_id": "skill-cpp",
                "canonical_name": "C++",
                "aliases": ["C plus plus"],
            }
        ],
        "role_prototypes_20.json": [{"id": "role-test", "name": "测试工程师"}],
    }


def _write_minimal_package(
    root: Path,
    mutate: object | None = None,
) -> Path:
    records = _minimal_package_records()
    if mutate is not None:
        mutate(records)

    payload_text: dict[str, str] = {}
    for filename, value in records.items():
        if filename.endswith(".jsonl"):
            text = _jsonl(value)
        else:
            text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        payload_text[filename] = text
        (root / filename).write_text(text, encoding="utf-8")

    file_hashes = {
        filename: _sha256_text(text) for filename, text in payload_text.items()
    }
    manifest = {
        "dataset_id": "rolepulse-test-v1",
        "dataset_version": "1",
        "dataset_sha256": _dataset_sha256(file_hashes),
        "counts": {
            "role_prototypes": 1,
            "jobs": 1,
            "job_requirements": 1,
            "job_responsibilities": 1,
            "resumes": 1,
            "resume_skills": 1,
            "resume_projects": 1,
            "matching_cases": 1,
        },
        "splits": {
            "jobs": {"blind_test": 0, "dev": 1, "validation": 0},
            "resumes": {"blind_test": 0, "dev": 1, "validation": 0},
            "matching_cases": {"blind_test": 0, "dev": 1, "validation": 0},
        },
        "labels": {"high": 1, "medium": 0, "low": 0},
        "file_sha256": file_hashes,
    }
    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return root


def _scoring_dataset(
    *,
    catalog: list[dict],
    jd_gold: list[dict] | None = None,
    jd_inputs: list[dict] | None = None,
    resume_gold: list[dict] | None = None,
    resume_inputs: list[dict] | None = None,
    matching_gold: list[dict] | None = None,
) -> BenchmarkDataset:
    return BenchmarkDataset(
        root=Path("."),
        manifest={"dataset_id": "unit-test", "dataset_sha256": "unit-test"},
        jd_inputs=tuple(jd_inputs or []),
        jd_gold=tuple(jd_gold or []),
        resume_inputs=tuple(resume_inputs or []),
        resume_gold=tuple(resume_gold or []),
        matching_gold=tuple(matching_gold or []),
        skill_catalog=tuple(catalog),
        role_prototypes=(),
    )


class NormalizeTests(unittest.TestCase):
    def test_skill_punctuation_is_preserved(self) -> None:
        self.assertEqual(normalize_key("C++"), "c++")
        self.assertEqual(normalize_key("CI-CD"), "ci-cd")
        self.assertEqual(normalize_key("CI/CD"), "ci/cd")

    def test_bool_and_fractional_levels_are_rejected(self) -> None:
        self.assertIsNone(level_number(True))
        self.assertIsNone(level_number(False))
        self.assertIsNone(level_number(2.5))
        self.assertEqual(level_number(2.0), 2)
        self.assertEqual(level_number("熟练"), 3)

    def test_title_normalization_does_not_erase_meaning(self) -> None:
        self.assertEqual(
            normalize_title("Java AI应用开发工程师（AI方向）"),
            "java ai应用开发工程师(ai方向)",
        )
        self.assertNotEqual(
            normalize_title("高级数据治理工程师"),
            normalize_title("数据治理工程师"),
        )

    def test_skill_resolver_accepts_string_ids(self) -> None:
        resolver = SkillResolver(
            [{"skill_id": "skill-cpp", "canonical_name": "C++", "aliases": []}]
        )
        self.assertEqual(resolver.resolve("skill-cpp").key, "skill-cpp")
        self.assertEqual(resolver.resolve("C++").key, "skill-cpp")


class MetricTests(unittest.TestCase):
    def test_counts_do_not_give_precision_one_when_gold_was_missed(self) -> None:
        result = Counts(fn=1).to_dict()
        self.assertEqual(result["precision"], 0.0)
        self.assertEqual(result["recall"], 0.0)
        self.assertEqual(result["f1"], 0.0)
        self.assertEqual(Counts().to_dict()["f1"], 1.0)

    def test_invalid_classification_is_counted_as_an_error(self) -> None:
        result = classification_metrics(["high"], ["invalid"])
        self.assertEqual(result["accuracy"], 0.0)
        self.assertEqual(result["invalid_prediction_count"], 1)
        self.assertEqual(result["macro_f1"], 0.0)
        self.assertEqual(result["per_class"]["high"]["precision"], 0.0)
        self.assertEqual(result["per_class"]["high"]["recall"], 0.0)

    def test_classification_macro_f1_uses_gold_labels_present_in_split(self) -> None:
        result = classification_metrics(["high"], ["high"])
        self.assertEqual(result["macro_f1"], 1.0)
        self.assertAlmostEqual(result["macro_f1_all_labels"], 1 / 3, places=6)
        self.assertEqual(result["present_labels"], ["high"])
        self.assertEqual(result["per_class"]["medium"]["support"], 0)

    def test_responsibility_matching_maximizes_cardinality_first(self) -> None:
        scores = {
            ("g0", "p0"): (0.99, 1.0),
            ("g0", "p1"): (0.60, 1.0),
            ("g1", "p0"): (0.60, 1.0),
            ("g1", "p1"): (0.0, 0.0),
        }
        with patch(
            "app.evaluation.metrics.token_overlap",
            side_effect=lambda gold, prediction: scores[(gold, prediction)],
        ):
            counts, pairs = match_responsibilities(
                ["g0", "g1"],
                ["p0", "p1"],
                f1_threshold=0.50,
                coverage_threshold=0.50,
            )
        self.assertEqual(counts, Counts(tp=2, fp=0, fn=0))
        self.assertEqual({(gold, prediction) for gold, prediction, _ in pairs}, {(0, 1), (1, 0)})

    def test_match_label_validation_and_boundaries(self) -> None:
        self.assertEqual(derive_match_label(75, True), "high")
        self.assertEqual(derive_match_label(55, True), "medium")
        self.assertEqual(derive_match_label(100, False), "low")
        with self.assertRaises(ValueError):
            derive_match_label(True, True)
        with self.assertRaises(ValueError):
            derive_match_label(float("nan"), True)
        with self.assertRaises(ValueError):
            EvaluationConfig(split="dev", high_threshold=55, low_threshold=75)


class DatasetValidationTests(unittest.TestCase):
    def test_minimal_package_passes_strict_validation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory))
            dataset = BenchmarkDataset.load(root)
        self.assertEqual(dataset.summary()["counts"]["matching_cases"], 1)

    def test_manifest_requires_hash_for_every_core_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory))
            manifest_path = root / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["file_sha256"].pop("skill_catalog.json")
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(DatasetValidationError, "missing required file hashes"):
                BenchmarkDataset.load(root)

    def test_manifest_requires_valid_dataset_sha256(self) -> None:
        for invalid_hash in (None, "a" * 63, "A" * 64, "g" * 64):
            with self.subTest(invalid_hash=invalid_hash):
                with tempfile.TemporaryDirectory() as directory:
                    root = _write_minimal_package(Path(directory))
                    manifest_path = root / "manifest.json"
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    if invalid_hash is None:
                        manifest.pop("dataset_sha256")
                    else:
                        manifest["dataset_sha256"] = invalid_hash
                    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                    with self.assertRaisesRegex(
                        DatasetValidationError,
                        "missing or invalid dataset_sha256",
                    ):
                        BenchmarkDataset.load(root, verify_hashes=False)

    def test_manifest_dataset_sha256_is_recomputed_from_file_hash_map(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory))
            manifest_path = root / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["dataset_sha256"] = "0" * 64
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(DatasetValidationError, "Dataset SHA-256 mismatch"):
                BenchmarkDataset.load(root, verify_hashes=False)

    def test_manifest_hash_paths_cannot_escape_dataset_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            root = parent / "dataset"
            root.mkdir()
            _write_minimal_package(root)
            outside = parent / "outside.json"
            outside.write_text("{}", encoding="utf-8")
            manifest_path = root / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["file_sha256"]["../outside.json"] = _sha256_text("{}")
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            with self.assertRaisesRegex(
                DatasetValidationError,
                "escapes the dataset directory",
            ):
                BenchmarkDataset.load(root)

    def test_raw_hash_is_verified_even_without_file_hash_verification(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            records["jd_inputs_120.jsonl"][0]["raw_hash"] = "0" * 64

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            with self.assertRaisesRegex(DatasetValidationError, "JD raw_hash mismatch"):
                BenchmarkDataset.load(root, verify_hashes=False)

    def test_skill_foreign_keys_are_verified(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            records["jd_gold_120.jsonl"][0]["gold"]["skills"][0][
                "skill_id"
            ] = "skill-unknown"

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            with self.assertRaisesRegex(DatasetValidationError, "unknown skill_id"):
                BenchmarkDataset.load(root, verify_hashes=False)

    def test_matching_statuses_must_be_disjoint_and_cover_job(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            gold = records["matching_gold_720.jsonl"][0]["gold"]
            gold["partial_skill_ids"] = ["skill-cpp"]

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            with self.assertRaisesRegex(DatasetValidationError, "statuses overlap"):
                BenchmarkDataset.load(root, verify_hashes=False)

    def test_job_version_id_is_required(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            records["matching_gold_720.jsonl"][0]["job_version_id"] = ""

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            with self.assertRaisesRegex(DatasetValidationError, "missing job_version_id"):
                BenchmarkDataset.load(root, verify_hashes=False)

    def test_false_hard_gate_requires_low_label(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            gold = records["matching_gold_720.jsonl"][0]["gold"]
            gold["hard_gate_passed"] = False
            gold["missing_skill_ids"] = ["skill-cpp"]
            gold["matched_skill_ids"] = []

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            with self.assertRaisesRegex(DatasetValidationError, "must be low"):
                BenchmarkDataset.load(root, verify_hashes=False)

    def test_insufficient_evidence_hard_gate_may_still_pass(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            gold = records["matching_gold_720.jsonl"][0]["gold"]
            gold["matched_skill_ids"] = []
            gold["insufficient_evidence_ids"] = ["skill-cpp"]

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            dataset = BenchmarkDataset.load(root, verify_hashes=False)
        self.assertTrue(dataset.matching_gold[0]["gold"]["hard_gate_passed"])

    def test_missing_hard_gate_cannot_pass(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            gold = records["matching_gold_720.jsonl"][0]["gold"]
            gold["matched_skill_ids"] = []
            gold["missing_skill_ids"] = ["skill-cpp"]

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            with self.assertRaisesRegex(DatasetValidationError, "hard-gate Gold"):
                BenchmarkDataset.load(root, verify_hashes=False)

    def test_failed_hard_gate_requires_an_unmet_hard_gate_status(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            gold = records["matching_gold_720.jsonl"][0]["gold"]
            gold["hard_gate_passed"] = False
            gold["label"] = "low"

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            with self.assertRaisesRegex(DatasetValidationError, "hard-gate Gold"):
                BenchmarkDataset.load(root, verify_hashes=False)

    def test_failed_hard_gate_accepts_insufficient_evidence_status(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            gold = records["matching_gold_720.jsonl"][0]["gold"]
            gold["matched_skill_ids"] = []
            gold["insufficient_evidence_ids"] = ["skill-cpp"]
            gold["hard_gate_passed"] = False
            gold["label"] = "low"

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            manifest_path = root / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["labels"] = {"high": 0, "medium": 0, "low": 1}
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            dataset = BenchmarkDataset.load(root, verify_hashes=False)
        self.assertFalse(dataset.matching_gold[0]["gold"]["hard_gate_passed"])

    def test_job_version_resume_pair_must_be_unique(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            duplicate = copy.deepcopy(records["matching_gold_720.jsonl"][0])
            duplicate["case_id"] = "CASE-2"
            records["matching_gold_720.jsonl"].append(duplicate)

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            with self.assertRaisesRegex(DatasetValidationError, "Duplicate matching pair"):
                BenchmarkDataset.load(root, verify_hashes=False)

    def test_matching_cases_must_cover_every_resume(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            resume_input = copy.deepcopy(records["resume_inputs_360.jsonl"][0])
            resume_input["resume_id"] = "RES-2"
            records["resume_inputs_360.jsonl"].append(resume_input)
            resume_gold = copy.deepcopy(records["resume_gold_360.jsonl"][0])
            resume_gold["resume_id"] = "RES-2"
            records["resume_gold_360.jsonl"].append(resume_gold)

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            with self.assertRaisesRegex(
                DatasetValidationError,
                "do not cover every benchmark resume",
            ):
                BenchmarkDataset.load(root, verify_hashes=False)

    def test_transfer_credit_must_be_a_finite_unit_interval_number(self) -> None:
        invalid_credits = (True, "0.5", -0.01, 1.01, float("nan"), float("inf"))
        for invalid_credit in invalid_credits:
            with self.subTest(invalid_credit=invalid_credit):
                def mutate(records: dict[str, object]) -> None:
                    records["matching_gold_720.jsonl"][0]["gold"][
                        "transferable_skills"
                    ] = [{
                        "from_skill_id": "skill-cpp",
                        "target_skill_id": "skill-cpp",
                        "transfer_credit": invalid_credit,
                    }]

                with tempfile.TemporaryDirectory() as directory:
                    root = _write_minimal_package(Path(directory), mutate)
                    with self.assertRaisesRegex(
                        DatasetValidationError,
                        "invalid transfer_credit",
                    ):
                        BenchmarkDataset.load(root, verify_hashes=False)

    def test_transfer_source_must_belong_to_resume(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            records["skill_catalog.json"].append({
                "skill_id": "skill-other",
                "canonical_name": "Other",
                "aliases": [],
            })
            records["matching_gold_720.jsonl"][0]["gold"][
                "transferable_skills"
            ] = [{
                "from_skill_id": "skill-other",
                "target_skill_id": "skill-cpp",
                "transfer_credit": 0.5,
            }]

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            with self.assertRaisesRegex(DatasetValidationError, "source is not in the resume"):
                BenchmarkDataset.load(root, verify_hashes=False)

    def test_transfer_target_must_belong_to_job(self) -> None:
        def mutate(records: dict[str, object]) -> None:
            records["skill_catalog.json"].append({
                "skill_id": "skill-other",
                "canonical_name": "Other",
                "aliases": [],
            })
            records["matching_gold_720.jsonl"][0]["gold"][
                "transferable_skills"
            ] = [{
                "from_skill_id": "skill-cpp",
                "target_skill_id": "skill-other",
                "transfer_credit": 0.5,
            }]

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            with self.assertRaisesRegex(DatasetValidationError, "target is not in the job"):
                BenchmarkDataset.load(root, verify_hashes=False)

    def test_transfer_relations_must_be_unique(self) -> None:
        relation = {
            "from_skill_id": "skill-cpp",
            "target_skill_id": "skill-cpp",
            "transfer_credit": 0.5,
        }

        def mutate(records: dict[str, object]) -> None:
            records["matching_gold_720.jsonl"][0]["gold"][
                "transferable_skills"
            ] = [relation, copy.deepcopy(relation)]

        with tempfile.TemporaryDirectory() as directory:
            root = _write_minimal_package(Path(directory), mutate)
            with self.assertRaisesRegex(DatasetValidationError, "duplicate transfer relation"):
                BenchmarkDataset.load(root, verify_hashes=False)


class RunnerMetricTests(unittest.TestCase):
    @staticmethod
    def _jd_graph_fixture() -> tuple[BenchmarkDataset, dict[str, dict]]:
        catalog = [
            {"skill_id": "skill-a", "canonical_name": "Skill A", "aliases": []},
            {"skill_id": "skill-b", "canonical_name": "Skill B", "aliases": []},
        ]
        jd_gold = [{
            "jd_id": "JOB-1",
            "split": "dev",
            "gold": {
                "normalized_title": "平台工程师",
                "role_family": "软件工程",
                "skills": [
                    {"skill_id": "skill-a", "requirement_type": "required"},
                    {"skill_id": "skill-b", "requirement_type": "optional"},
                ],
                "responsibilities": [{
                    "description": "建设稳定的平台服务",
                    "linked_skill_ids": ["skill-a"],
                }],
            },
        }]
        dataset = _scoring_dataset(
            catalog=catalog,
            jd_inputs=[{
                "jd_id": "JOB-1",
                "split": "dev",
                "difficulty": "hard",
                "format_type": "plain",
            }],
            jd_gold=jd_gold,
        )
        prediction = {
            "JOB-1": {
                "normalized_title": "平台工程师",
                "skills": [
                    {"skill_id": "skill-a", "requirement_type": "required"},
                    {"skill_id": "skill-b", "requirement_type": "optional"},
                ],
                "responsibilities": ["建设稳定的平台服务"],
                "capability_graph": {
                    "role": {"id": "role-platform", "name": "平台工程师"},
                    "responsibilities": [{
                        "id": "predicted-responsibility-id",
                        "description": "建设稳定的平台服务",
                    }],
                    "skills": [
                        {"id": "skill-a", "name": "Skill A"},
                        {"id": "skill-b", "name": "Skill B"},
                    ],
                    "requirements": [
                        {
                            "skill_id": "skill-a",
                            "requirement_type": "required",
                        },
                        {
                            "skill_id": "skill-b",
                            "requirement_type": "optional",
                        },
                    ],
                    "responsibility_skills": [{
                        "responsibility_id": "predicted-responsibility-id",
                        "skill_id": "skill-a",
                    }],
                },
            }
        }
        return dataset, prediction

    def test_capability_graph_scores_schema_edges_after_responsibility_mapping(self) -> None:
        dataset, predictions = self._jd_graph_fixture()
        metrics, errors, rows = score_jd(
            dataset,
            predictions,
            EvaluationConfig(split="dev", bootstrap_iterations=0),
        )
        self.assertEqual(metrics["capability_graph_node_micro"]["f1"], 1.0)
        self.assertEqual(metrics["capability_graph_relation_micro"]["f1"], 1.0)
        self.assertEqual(
            metrics["capability_graph_responsibility_skill_micro"]["f1"], 1.0
        )
        self.assertEqual(metrics["capability_graph_required_skill_recall"], 1.0)
        self.assertEqual(rows[0]["capability_graph_node_f1"], 1.0)
        self.assertEqual(rows[0]["capability_graph_relation_f1"], 1.0)
        self.assertFalse(
            any(error["task"].startswith("capability_graph") for error in errors)
        )

    def test_capability_graph_missing_and_extra_edges_do_not_change_node_f1(self) -> None:
        dataset, predictions = self._jd_graph_fixture()
        graph = predictions["JOB-1"]["capability_graph"]
        graph["requirements"] = [{
            "skill_id": "skill-b",
            "requirement_type": "optional",
        }]
        graph["responsibility_skills"] = [{
            "responsibility_id": "predicted-responsibility-id",
            "skill_id": "skill-b",
        }]

        metrics, errors, rows = score_jd(
            dataset,
            predictions,
            EvaluationConfig(split="dev", bootstrap_iterations=0),
        )

        self.assertEqual(metrics["capability_graph_node_micro"]["f1"], 1.0)
        self.assertEqual(
            metrics["capability_graph_relation_micro"],
            {
                "tp": 2,
                "fp": 1,
                "fn": 2,
                "precision": 0.666667,
                "recall": 0.5,
                "f1": 0.571429,
            },
        )
        self.assertEqual(
            metrics["capability_graph_responsibility_skill_micro"]["fp"], 1
        )
        self.assertEqual(
            metrics["capability_graph_responsibility_skill_micro"]["fn"], 1
        )
        self.assertEqual(metrics["capability_graph_required_skill_recall"], 0.0)
        self.assertEqual(rows[0]["capability_graph_node_f1"], 1.0)
        self.assertEqual(rows[0]["capability_graph_relation_f1"], 0.571429)
        graph_errors = [
            error for error in errors if error["task"] == "capability_graph_relations"
        ]
        self.assertEqual(len(graph_errors), 1)

    def test_capability_graph_wrong_role_invalidates_role_origin_edges(self) -> None:
        dataset, predictions = self._jd_graph_fixture()
        predictions["JOB-1"]["capability_graph"]["role"]["name"] = "错误岗位"

        metrics, _, rows = score_jd(
            dataset,
            predictions,
            EvaluationConfig(split="dev", bootstrap_iterations=0),
        )

        self.assertEqual(
            metrics["capability_graph_node_micro"],
            {
                "tp": 3,
                "fp": 1,
                "fn": 1,
                "precision": 0.75,
                "recall": 0.75,
                "f1": 0.75,
            },
        )
        self.assertEqual(
            metrics["capability_graph_relation_micro"],
            {
                "tp": 1,
                "fp": 3,
                "fn": 3,
                "precision": 0.25,
                "recall": 0.25,
                "f1": 0.25,
            },
        )
        self.assertEqual(metrics["capability_graph_required_skill_recall"], 0.0)
        self.assertEqual(rows[0]["capability_graph_node_f1"], 0.75)
        self.assertEqual(rows[0]["capability_graph_relation_f1"], 0.25)

    def test_resume_level_and_project_denominators(self) -> None:
        catalog = [
            {"skill_id": "skill-a", "canonical_name": "Skill A", "aliases": []},
            {"skill_id": "skill-b", "canonical_name": "Skill B", "aliases": []},
        ]
        resume_gold = [
            {
                "resume_id": "RES-1",
                "split": "dev",
                "gold": {
                    "basic_info": {},
                    "education": [],
                    "industries": [],
                    "skills": [
                        {
                            "skill_id": "skill-a",
                            "proficiency_level": 3,
                            "project_id": "GOLD-PROJECT",
                            "evidence_line": 1,
                            "evidence_start": 0,
                            "evidence_end": 1,
                        },
                        {
                            "skill_id": "skill-b",
                            "proficiency_level": 2,
                            "project_id": "",
                            "evidence_line": 2,
                            "evidence_start": 2,
                            "evidence_end": 3,
                        },
                    ],
                    "projects": [
                        {
                            "project_id": "GOLD-PROJECT",
                            "project_name": "Alpha Project",
                        }
                    ],
                },
            }
        ]
        dataset = _scoring_dataset(
            catalog=catalog,
            resume_inputs=[{"resume_id": "RES-1", "split": "dev"}],
            resume_gold=resume_gold,
        )
        predictions = {
            "RES-1": {
                "skills": [
                    {
                        "skill_id": "skill-a",
                        "proficiency": 3,
                        "project_id": "PRED-PROJECT",
                    },
                    {"skill_id": "skill-b", "proficiency": True},
                ],
                "projects": [
                    {"id": "PRED-PROJECT", "name": "Alpha Project"}
                ],
                "basic_info": {},
                "education": [],
                "industries": [],
            }
        }
        metrics, _, _ = score_resume(
            dataset,
            predictions,
            EvaluationConfig(split="dev", bootstrap_iterations=0),
        )
        self.assertEqual(metrics["proficiency_exact_accuracy"], 0.5)
        self.assertEqual(metrics["proficiency_adjacent_accuracy"], 0.5)
        self.assertEqual(metrics["matched_skill_proficiency_exact_accuracy"], 0.5)
        self.assertEqual(metrics["project_link_gold_count"], 1)
        self.assertEqual(metrics["project_link_accuracy"], 1.0)

    def test_matching_api_status_fields_and_extra_predictions(self) -> None:
        catalog = [
            {"skill_id": skill_id, "canonical_name": skill_id, "aliases": []}
            for skill_id in ("s1", "s2", "s3", "s4", "extra")
        ]
        matching_gold = [
            {
                "case_id": "CASE-1",
                "job_id": "JOB-1",
                "resume_id": "RES-1",
                "split": "dev",
                "scenario": "unit",
                "gold": {
                    "label": "high",
                    "hard_gate_passed": True,
                    "matched_skill_ids": ["s1"],
                    "partial_skill_ids": ["s2"],
                    "missing_skill_ids": ["s3"],
                    "insufficient_evidence_ids": ["s4"],
                    "transferable_skills": [],
                },
            }
        ]
        dataset = _scoring_dataset(catalog=catalog, matching_gold=matching_gold)
        predictions = {
            "CASE-1": {
                "score": 80,
                "hard_gate_passed": True,
                "matched_skills": [
                    {"skill_id": "s1"},
                    {"skill_id": "extra"},
                ],
                "partial_skills": [{"skill_id": "s2"}],
                "missing_skill_ids": "s3",
                "insufficient_evidence_skills": [{"skill_id": "s4"}],
                "transferable_skills": [],
            }
        }
        metrics, _, _, _ = score_matching(
            dataset,
            predictions,
            EvaluationConfig(split="dev", bootstrap_iterations=0),
        )
        self.assertEqual(metrics["skill_status_classification"]["accuracy"], 1.0)
        self.assertEqual(metrics["skill_status_extra_prediction_count"], 1)
        self.assertEqual(
            metrics["skill_status_by_category"]["matched"]["tp"], 1
        )
        self.assertEqual(
            metrics["skill_status_by_category"]["matched"]["fp"], 1
        )
        for status in ("partial", "missing", "insufficient_evidence"):
            self.assertEqual(metrics["skill_status_by_category"][status]["tp"], 1)

    def test_partial_invalid_matching_payload_cannot_use_explicit_label(self) -> None:
        catalog = [{"skill_id": "s1", "canonical_name": "s1", "aliases": []}]
        matching_gold = [
            {
                "case_id": "CASE-1",
                "job_id": "JOB-1",
                "resume_id": "RES-1",
                "split": "dev",
                "scenario": "unit",
                "gold": {
                    "label": "high",
                    "hard_gate_passed": True,
                    "matched_skill_ids": ["s1"],
                    "partial_skill_ids": [],
                    "missing_skill_ids": [],
                    "insufficient_evidence_ids": [],
                    "transferable_skills": [],
                },
            }
        ]
        dataset = _scoring_dataset(catalog=catalog, matching_gold=matching_gold)
        metrics, _, rows, _ = score_matching(
            dataset,
            {
                "CASE-1": {
                    "label": "high",
                    "score": "not-a-number",
                    "hard_gate_passed": True,
                }
            },
            EvaluationConfig(split="dev", bootstrap_iterations=0),
        )
        self.assertEqual(rows[0]["prediction_label"], "invalid")
        self.assertEqual(metrics["invalid_prediction_count"], 1)
        self.assertEqual(metrics["accuracy"], 0.0)

    def test_explicit_label_cannot_override_failed_hard_gate(self) -> None:
        matching_gold = [
            {
                "case_id": "CASE-1",
                "job_id": "JOB-1",
                "resume_id": "RES-1",
                "split": "dev",
                "scenario": "unit",
                "gold": {
                    "label": "low",
                    "hard_gate_passed": False,
                    "matched_skill_ids": [],
                    "partial_skill_ids": [],
                    "missing_skill_ids": [],
                    "insufficient_evidence_ids": [],
                    "transferable_skills": [],
                },
            }
        ]
        dataset = _scoring_dataset(catalog=[], matching_gold=matching_gold)

        metrics, errors, rows, _ = score_matching(
            dataset,
            {
                "CASE-1": {
                    "label": "high",
                    "hard_gate_passed": False,
                }
            },
            EvaluationConfig(split="dev", bootstrap_iterations=0),
        )

        self.assertEqual(rows[0]["prediction_label"], "low")
        self.assertEqual(metrics["accuracy"], 1.0)
        self.assertTrue(
            any(error["error_type"] == "label_hard_gate_conflict" for error in errors)
        )

    def test_predictions_from_other_splits_are_rejected(self) -> None:
        matching_gold = [
            {
                "case_id": "CASE-DEV",
                "job_id": "JOB-1",
                "resume_id": "RES-1",
                "split": "dev",
                "scenario": "unit",
                "gold": {
                    "label": "low",
                    "hard_gate_passed": False,
                    "matched_skill_ids": [],
                    "partial_skill_ids": [],
                    "missing_skill_ids": [],
                    "insufficient_evidence_ids": [],
                    "transferable_skills": [],
                },
            },
            {
                "case_id": "CASE-VALIDATION",
                "job_id": "JOB-2",
                "resume_id": "RES-2",
                "split": "validation",
                "scenario": "unit",
                "gold": {
                    "label": "low",
                    "hard_gate_passed": False,
                    "matched_skill_ids": [],
                    "partial_skill_ids": [],
                    "missing_skill_ids": [],
                    "insufficient_evidence_ids": [],
                    "transferable_skills": [],
                },
            },
        ]
        dataset = _scoring_dataset(catalog=[], matching_gold=matching_gold)

        with self.assertRaisesRegex(
            DatasetValidationError,
            r"unknown IDs: \['CASE-VALIDATION'\]",
        ):
            score_matching(
                dataset,
                {
                    "CASE-DEV": {"label": "low"},
                    "CASE-VALIDATION": {"label": "low"},
                },
                EvaluationConfig(split="dev", bootstrap_iterations=0),
            )


if __name__ == "__main__":
    unittest.main()
