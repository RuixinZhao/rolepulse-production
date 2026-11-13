from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.evaluation import cli


def _write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _write_jsonl(path: Path, records: list[dict]) -> None:
    path.write_text(
        "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
        encoding="utf-8",
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _dataset_sha256(file_hashes: dict[str, str]) -> str:
    payload = "\n".join(
        f"{filename}:{file_hashes[filename]}" for filename in sorted(file_hashes)
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _build_dataset(root: Path) -> None:
    jd_raw_text = "Python 工程师，负责建设服务。"
    resume_raw_text = "测试人\nPython工程师\nPython 项目证据"
    jd_inputs = [{
        "jd_id": "JOB-1",
        "raw_text": jd_raw_text,
        "raw_hash": hashlib.sha256(jd_raw_text.encode("utf-8")).hexdigest(),
        "split": "dev",
        "difficulty": "easy",
        "format_type": "plain",
    }]
    jd_gold = [{
        "jd_id": "JOB-1",
        "split": "dev",
        "gold": {
            "normalized_title": "Python工程师",
            "role_family": "软件工程",
            "responsibilities": [{
                "description": "负责建设服务",
                "linked_skill_ids": ["skill_python"],
            }],
            "skills": [{
                "skill_id": "skill_python",
                "skill_name": "Python",
                "requirement_type": "required",
                "required_level": 3,
                "hard_gate": True,
            }],
        },
    }]
    resume_inputs = [{
        "resume_id": "RES-1",
        "raw_text": resume_raw_text,
        "raw_hash": hashlib.sha256(resume_raw_text.encode("utf-8")).hexdigest(),
        "filename": "RES-1.docx",
        "document_format": "docx",
        "layout_type": "single_column",
        "split": "dev",
        "difficulty": "easy",
        "synthetic": True,
    }]
    resume_gold = [{
        "resume_id": "RES-1",
        "split": "dev",
        "gold": {
            "basic_info": {"name": "测试人", "target_role": "Python工程师"},
            "education": [],
            "industries": [],
            "projects": [{
                "project_id": "PRJ-1",
                "project_name": "Python项目",
                "linked_skill_ids": ["skill_python"],
            }],
            "skills": [{
                "skill_id": "skill_python",
                "skill_name": "Python",
                "proficiency_level": 3,
                "project_id": "PRJ-1",
                "evidence_line": 3,
                "evidence_start": 15,
                "evidence_end": 21,
            }],
        },
    }]
    matching_gold = [{
        "case_id": "CASE-1",
        "job_id": "JOB-1",
        "job_version_id": "JOB-1-V1",
        "resume_id": "RES-1",
        "split": "dev",
        "scenario": "direct",
        "gold": {
            "label": "high",
            "hard_gate_passed": True,
            "matched_skill_ids": ["skill_python"],
            "partial_skill_ids": [],
            "missing_skill_ids": [],
            "insufficient_evidence_ids": [],
            "transferable_skills": [],
        },
        "reference_rule": {"label": "low"},
    }]
    files = {
        "jd_inputs_120.jsonl": jd_inputs,
        "jd_gold_120.jsonl": jd_gold,
        "resume_inputs_360.jsonl": resume_inputs,
        "resume_gold_360.jsonl": resume_gold,
        "matching_gold_720.jsonl": matching_gold,
    }
    for filename, records in files.items():
        _write_jsonl(root / filename, records)
    _write_json(
        root / "skill_catalog.json",
        [{
            "skill_id": "skill_python",
            "canonical_name": "Python",
            "aliases": ["Python3"],
        }],
    )
    _write_json(
        root / "role_prototypes_20.json",
        [{"id": "role_python", "name": "Python工程师"}],
    )
    hashed_files = [*files, "skill_catalog.json", "role_prototypes_20.json"]
    file_hashes = {filename: _sha256(root / filename) for filename in hashed_files}
    _write_json(
        root / "manifest.json",
        {
            "dataset_id": "mini-rolepulse-v1",
            "dataset_version": "1.0",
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
        },
    )


def _build_predictions(root: Path, *, correct: bool = True) -> None:
    _write_jsonl(
        root / "jd_predictions.jsonl",
        [{
            "jd_id": "JOB-1",
            "prediction": {
                "normalized_title": "Python工程师" if correct else "错误岗位",
                "required_skills": ["Python"] if correct else [],
                "optional_skills": [],
                "responsibilities": [{
                    "description": "负责建设服务",
                    "linked_skill_ids": ["skill_python"],
                }] if correct else [],
                "capability_graph": {
                    "role": {
                        "id": "role_python",
                        "name": "Python工程师",
                    },
                    "skills": [{
                        "id": "skill_python",
                        "name": "Python",
                    }],
                    "responsibilities": [{
                        "id": "resp-1",
                        "description": "负责建设服务",
                        "linked_skill_ids": ["skill_python"],
                    }],
                    "requirements": [{
                        "skill_id": "skill_python",
                        "requirement_type": "required",
                    }],
                    "responsibility_skills": [{
                        "responsibility_id": "resp-1",
                        "skill_id": "skill_python",
                    }],
                } if correct else {},
            },
        }],
    )
    _write_jsonl(
        root / "resume_predictions.jsonl",
        [{
            "resume_id": "RES-1",
            "prediction": {
                "basic_info": {
                    "name": "测试人" if correct else "错误姓名",
                    "target_role": "Python工程师" if correct else "错误岗位",
                },
                "education": [],
                "industries": [],
                "projects": [{
                    "project_id": "PRJ-1",
                    "project_name": "Python项目",
                    "linked_skill_ids": ["skill_python"],
                }] if correct else [],
                "skills": [{
                    "skill_id": "skill_python",
                    "skill_name": "Python",
                    "proficiency_level": 3,
                    "project_id": "PRJ-1",
                    "evidence_line": 3,
                }] if correct else [],
            },
        }],
    )
    _write_jsonl(
        root / "matching_predictions.jsonl",
        [{
            "case_id": "CASE-1",
            "prediction": {
                "score": 90 if correct else 10,
                "hard_gate_passed": True,
                "matched_skill_ids": ["skill_python"] if correct else [],
                "partial_skill_ids": [],
                "missing_skill_ids": [] if correct else ["skill_python"],
                "insufficient_evidence_ids": [],
                "transferable_skills": [],
            },
        }],
    )


class _FakeHttpAdapter:
    jd_error: dict | None = None

    def __init__(self, *_: object, **__: object) -> None:
        pass

    def __enter__(self) -> "_FakeHttpAdapter":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def register_or_login(self, **_: object) -> dict:
        return {"user": {"id": "evaluation-user"}}

    def collect_jd(
        self,
        records: object,
        output_path: str | Path,
        **_: object,
    ) -> dict:
        if self.jd_error is not None:
            _write_jsonl(
                Path(output_path),
                [{"jd_id": "JOB-1", "error": dict(self.jd_error)}],
            )
        else:
            _write_jsonl(
                Path(output_path),
                [{
                    "jd_id": "JOB-1",
                    "prediction": {
                        "normalized_title": "Python工程师",
                        "required_skills": ["Python"],
                        "optional_skills": [],
                        "responsibilities": [{
                            "description": "负责建设服务",
                            "linked_skill_ids": ["skill_python"],
                        }],
                        "capability_graph": {
                            "role": {
                                "id": "role_python",
                                "name": "Python工程师",
                            },
                            "skills": [{
                                "id": "skill_python",
                                "name": "Python",
                            }],
                            "responsibilities": [{
                                "id": "resp-1",
                                "description": "负责建设服务",
                                "linked_skill_ids": ["skill_python"],
                            }],
                            "requirements": [{
                                "skill_id": "skill_python",
                                "requirement_type": "required",
                            }],
                            "responsibility_skills": [{
                                "responsibility_id": "resp-1",
                                "skill_id": "skill_python",
                            }],
                        },
                    },
                }],
            )
        return {}

    def collect_matches(
        self,
        pair_manifest: object,
        job_id_map: object,
        resume_id_map: object,
        output_path: str | Path,
        **_: object,
    ) -> None:
        _write_jsonl(
            Path(output_path),
            [{
                "case_id": "CASE-1",
                "prediction": {
                    "score": 90,
                    "hard_gate_passed": True,
                    "matched_skill_ids": ["skill_python"],
                    "partial_skill_ids": [],
                    "missing_skill_ids": [],
                    "insufficient_evidence_ids": [],
                    "transferable_skills": [],
                },
            }],
        )

    def collect_resumes(
        self,
        records: object,
        manifest: object,
        output_path: str | Path,
        **_: object,
    ) -> dict:
        resume_id_map = {"RES-1": "system-resume-1"}
        _write_jsonl(
            Path(output_path),
            [{
                "resume_id": "RES-1",
                "system_resume_id": "system-resume-1",
                "stage": "confirmed",
                "confirmed": True,
                "prediction": {
                    "basic_info": {
                        "name": "测试人",
                        "target_role": "Python工程师",
                    },
                    "education": [],
                    "industries": [],
                    "projects": [{"id": "PRJ-1", "name": "Python项目"}],
                    "skills": [{
                        "skill_id": "skill_python",
                        "name": "Python",
                        "proficiency": "advanced",
                        "project_id": "PRJ-1",
                        "evidence_line": 3,
                    }],
                },
            }],
        )
        _write_json(Path(output_path).parent / "resume_id_map.json", resume_id_map)
        return resume_id_map


class EvaluationCliTests(unittest.TestCase):
    def _run(self, arguments: list[str]) -> tuple[int, str, str]:
        stdout = StringIO()
        stderr = StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            exit_code = cli.main(arguments)
        return exit_code, stdout.getvalue(), stderr.getvalue()

    def test_validate_dataset_reports_a_valid_package(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            dataset = Path(temporary_directory) / "dataset"
            dataset.mkdir()
            _build_dataset(dataset)

            exit_code, stdout, stderr = self._run(
                ["validate-dataset", "--dataset-dir", str(dataset)]
            )

        self.assertEqual(exit_code, cli.EXIT_SUCCESS)
        self.assertEqual(stderr, "")
        self.assertEqual(json.loads(stdout)["status"], "valid")

    def test_score_writes_the_complete_report_bundle(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            dataset = root / "dataset"
            predictions = root / "predictions"
            output = root / "report"
            dataset.mkdir()
            predictions.mkdir()
            _build_dataset(dataset)
            _build_predictions(predictions)

            exit_code, stdout, stderr = self._run([
                "score",
                "--dataset-dir", str(dataset),
                "--predictions-dir", str(predictions),
                "--output-dir", str(output),
                "--split", "dev",
                "--bootstrap-iterations", "10",
            ])

            expected = {
                "metrics.json",
                "summary.json",
                "confusion_matrix.csv",
                "stratified_metrics.csv",
                "errors_all.jsonl",
                "errors_top20.jsonl",
                "report.md",
                "run_manifest.json",
                "jd_details.csv",
                "jd_details.jsonl",
                "resume_details.csv",
                "resume_details.jsonl",
                "matching_details.csv",
                "matching_details.jsonl",
            }
            actual = {path.name for path in output.iterdir() if path.is_file()}
            summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))

        self.assertEqual(exit_code, cli.EXIT_SUCCESS)
        self.assertEqual(stderr, "")
        self.assertEqual(json.loads(stdout)["status"], "passed")
        self.assertTrue(expected.issubset(actual))
        self.assertEqual(summary["status"], "passed")
        self.assertEqual(summary["primary_metrics"]["matching_accuracy"], 1.0)

    def test_failed_gates_return_exit_code_three(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            dataset = root / "dataset"
            predictions = root / "predictions"
            output = root / "report"
            dataset.mkdir()
            predictions.mkdir()
            _build_dataset(dataset)
            _build_predictions(predictions, correct=False)

            exit_code, stdout, _ = self._run([
                "score",
                "--dataset-dir", str(dataset),
                "--predictions-dir", str(predictions),
                "--output-dir", str(output),
                "--split", "dev",
                "--bootstrap-iterations", "10",
            ])

        self.assertEqual(exit_code, cli.EXIT_GATE_FAILURE)
        self.assertEqual(json.loads(stdout)["status"], "not_passed")

    def test_blind_test_requires_frozen_mode(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            dataset = root / "dataset"
            predictions = root / "predictions"
            output = root / "report"
            dataset.mkdir()
            predictions.mkdir()
            _build_dataset(dataset)
            _build_predictions(predictions)

            exit_code, _, stderr = self._run([
                "score",
                "--dataset-dir", str(dataset),
                "--predictions-dir", str(predictions),
                "--output-dir", str(output),
                "--split", "blind_test",
                "--bootstrap-iterations", "10",
            ])

        self.assertEqual(exit_code, cli.EXIT_INVALID_INPUT)
        self.assertIn("--frozen", json.loads(stderr)["message"])

    def test_output_directory_cannot_be_inside_dataset(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            dataset = root / "dataset"
            predictions = root / "predictions"
            dataset.mkdir()
            predictions.mkdir()
            _build_dataset(dataset)
            _build_predictions(predictions)

            exit_code, _, stderr = self._run([
                "score",
                "--dataset-dir", str(dataset),
                "--predictions-dir", str(predictions),
                "--output-dir", str(dataset / "report"),
                "--split", "dev",
            ])

        self.assertEqual(exit_code, cli.EXIT_INVALID_INPUT)
        self.assertIn("Output directory", json.loads(stderr)["message"])

    def test_materialize_resumes_creates_uploadable_manifest(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            dataset = root / "dataset"
            output = root / "documents"
            dataset.mkdir()
            _build_dataset(dataset)

            exit_code, stdout, stderr = self._run([
                "materialize-resumes",
                "--dataset-dir", str(dataset),
                "--output-dir", str(output),
                "--split", "dev",
                "--mode", "fast",
            ])
            manifest = json.loads(
                (output / "resume_files.json").read_text(encoding="utf-8")
            )
            materialized_suffix = Path(manifest[0]["path"]).suffix

        self.assertEqual(exit_code, cli.EXIT_SUCCESS)
        self.assertEqual(stderr, "")
        self.assertEqual(json.loads(stdout)["materialized_count"], 1)
        self.assertEqual(manifest[0]["resume_id"], "RES-1")
        self.assertEqual(materialized_suffix, ".docx")

    def test_id_map_preserves_structured_job_mapping(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "job-map.json"
            _write_json(path, {
                "JOB-1": {
                    "system_job_id": "role_001",
                    "system_job_version_id": "role_001_v2",
                }
            })

            value = cli._load_id_map(path, "job ID map")

        self.assertEqual(value["JOB-1"]["system_job_id"], "role_001")
        self.assertEqual(
            value["JOB-1"]["system_job_version_id"], "role_001_v2"
        )

    def test_run_matcher_writes_predictions_and_report(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            dataset = root / "dataset"
            output = root / "matcher"
            dataset.mkdir()
            _build_dataset(dataset)

            exit_code, stdout, stderr = self._run([
                "run-matcher",
                "--dataset-dir", str(dataset),
                "--output-dir", str(output),
                "--split", "dev",
                "--transfer-mode", "none",
                "--bootstrap-iterations", "10",
            ])
            prediction_exists = (
                output / "predictions" / "matching_predictions.jsonl"
            ).is_file()
            metrics_exists = (output / "metrics.json").is_file()
            matcher_metadata = json.loads(
                (
                    output
                    / "predictions"
                    / "matching_run_metadata.json"
                ).read_text(encoding="utf-8")
            )
            resume_contract_path = (
                output / "predictions" / "matching_run_contract.json"
            )
            resume_contract_exists = resume_contract_path.is_file()
            resume_contract = json.loads(
                resume_contract_path.read_text(encoding="utf-8")
            )

        self.assertIn(exit_code, {cli.EXIT_SUCCESS, cli.EXIT_GATE_FAILURE})
        self.assertEqual(stderr, "")
        self.assertIn(json.loads(stdout)["status"], {"passed", "not_passed"})
        self.assertTrue(prediction_exists)
        self.assertTrue(metrics_exists)
        self.assertTrue(resume_contract_exists)
        self.assertIn(
            matcher_metadata["engine_backend"],
            {"repository", "stdlib_compatible"},
        )
        self.assertEqual(matcher_metadata["transfer_mode"], "none")
        self.assertEqual(matcher_metadata["failed"], 0)
        self.assertEqual(
            resume_contract["engine_backend"],
            matcher_metadata["engine_backend"],
        )

    def test_run_matcher_resume_rejects_configuration_drift(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            dataset = root / "dataset"
            output = root / "matcher"
            dataset.mkdir()
            _build_dataset(dataset)

            initial_exit, _, initial_stderr = self._run([
                "run-matcher",
                "--dataset-dir", str(dataset),
                "--output-dir", str(output),
                "--split", "dev",
                "--transfer-mode", "none",
                "--evaluation-month", "2026-08",
                "--bootstrap-iterations", "10",
            ])
            resumed_exit, _, resumed_stderr = self._run([
                "run-matcher",
                "--dataset-dir", str(dataset),
                "--output-dir", str(output),
                "--split", "dev",
                "--transfer-mode", "none",
                "--evaluation-month", "2026-07",
                "--bootstrap-iterations", "10",
                "--resume",
            ])

        self.assertIn(initial_exit, {cli.EXIT_SUCCESS, cli.EXIT_GATE_FAILURE})
        self.assertEqual(initial_stderr, "")
        self.assertEqual(resumed_exit, cli.EXIT_RUNTIME_ERROR)
        self.assertIn(
            "different run configuration",
            json.loads(resumed_stderr)["message"],
        )


if __name__ == "__main__":
    unittest.main()
