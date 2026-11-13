from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app.evaluation.match_engine_runner import (
    MatchEngineRunnerError,
    TransferEdge,
    _freshness_function,
    _job_inputs,
    _load_prediction_checkpoint,
    _matcher_implementation_sha256,
    _result_prediction,
    _resume_inputs,
    _rewrite_prediction_checkpoint,
    _validate_resume_contract,
    dev_transfer_catalog,
    transfer_catalog_sha256,
)


class _Dataset:
    def records(self, kind: str, split: str):
        assert split == "dev"
        if kind == "matching_gold":
            return [
                {
                    "gold": {
                        "transferable_skills": [
                            {
                                "from_skill_id": "source",
                                "target_skill_id": "target",
                                "transfer_credit": 0.8,
                            },
                            {
                                "from_skill_id": "source",
                                "target_skill_id": "target",
                                "transfer_credit": 0.9,
                            },
                        ]
                    }
                }
            ]
        if kind == "jd_gold":
            return [{
                "jd_id": "JOB-1",
                "gold": {
                    "normalized_title": "测试工程师",
                    "industry": "软件",
                    "skills": [{
                        "skill_id": "skill-a",
                        "skill_name": "Python",
                        "requirement_type": "required",
                        "required_level": 3,
                        "importance": 0.9,
                        "hard_gate": True,
                    }],
                    "responsibilities": [{"description": "编写自动化测试"}],
                },
            }]
        if kind == "resume_gold":
            return [{
                "resume_id": "RES-1",
                "gold": {
                    "skills": [{
                        "skill_id": "skill-a",
                        "skill_name": "Python",
                        "proficiency_level": 3,
                        "evidence_strength": 0.9,
                        "last_used": "2026-07",
                        "project_id": "P-1",
                    }],
                    "projects": [],
                    "industries": ["软件"],
                },
            }]
        raise AssertionError(kind)


class MatchEngineRunnerTests(unittest.TestCase):
    def test_dev_catalog_deduplicates_and_keeps_max_weight(self) -> None:
        edges = dev_transfer_catalog(_Dataset())  # type: ignore[arg-type]
        self.assertEqual(edges, [TransferEdge("source", "target", 0.9)])

    def test_catalog_hash_is_order_independent(self) -> None:
        left = [TransferEdge("a", "b", 0.8), TransferEdge("c", "d", 0.7)]
        right = list(reversed(left))
        self.assertEqual(transfer_catalog_sha256(left), transfer_catalog_sha256(right))

    def test_gold_structured_conversion_uses_engine_level_names(self) -> None:
        jobs = _job_inputs(_Dataset(), "dev")  # type: ignore[arg-type]
        resumes = _resume_inputs(_Dataset(), "dev")  # type: ignore[arg-type]
        self.assertEqual(jobs["JOB-1"]["requirements"][0]["level_required"], "advanced")
        self.assertEqual(resumes["RES-1"]["skills"][0]["proficiency"], "advanced")

    def test_result_prediction_exposes_all_four_skill_states(self) -> None:
        profile = {"skills": [{"skill_id": "source", "name": "Source"}]}
        result = {
            "score": 75.0,
            "hard_gate_passed": True,
            "matched_skills": [{"skill_id": "m"}],
            "partial_skills": [{"skill_id": "p"}],
            "missing_skills": [{"skill_id": "x"}],
            "insufficient_evidence_skills": [{"skill_id": "i"}],
            "transferable_skills": [{
                "from_skill": "Source",
                "graph_node_id": "target",
                "name": "Target",
                "transfer_credit": 0.8,
            }],
        }
        prediction = _result_prediction(result, profile)
        self.assertEqual(prediction["matched_skill_ids"], ["m"])
        self.assertEqual(prediction["partial_skill_ids"], ["p"])
        self.assertEqual(prediction["missing_skill_ids"], ["x"])
        self.assertEqual(prediction["insufficient_evidence_ids"], ["i"])
        self.assertEqual(prediction["transferable_skills"][0]["from_skill_id"], "source")

    def test_frozen_freshness_clock(self) -> None:
        freshness = _freshness_function("2026-08")
        self.assertAlmostEqual(freshness("2026-08"), 1.0)
        self.assertAlmostEqual(freshness("2023-08"), 0.5)

    def test_resume_contract_rejects_configuration_drift(self) -> None:
        expected = {
            "runner": "repository_match_engine",
            "dataset_id": "dataset-v1",
            "dataset_sha256": "sha-v1",
            "split": "dev",
            "evaluation_month": "2026-08",
            "transfer_mode": "none",
            "transfer_source": "empty_catalog",
            "transfer_edge_count": 0,
            "transfer_catalog_sha256": "catalog-sha",
            "prediction_schema_version": 1,
            "matcher_implementation_sha256": "matcher-sha",
        }
        existing = {**expected, "evaluation_month": "2026-07"}

        with self.assertRaisesRegex(
            MatchEngineRunnerError,
            "evaluation_month='2026-07'",
        ):
            _validate_resume_contract(
                existing,
                expected,
                source=Path("matching_run_contract.json"),
            )

    def test_resume_retries_failed_records_without_duplicate_case_ids(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "matching_predictions.jsonl"
            path.write_text(
                json.dumps({
                    "case_id": "CASE-SUCCESS",
                    "prediction": {
                        "score": 80,
                        "hard_gate_passed": True,
                        "matched_skill_ids": [],
                        "partial_skill_ids": [],
                        "missing_skill_ids": [],
                        "insufficient_evidence_ids": [],
                        "transferable_skills": [],
                    },
                })
                + "\n"
                + json.dumps({
                    "case_id": "CASE-FAILED",
                    "error": "temporary failure",
                })
                + "\n",
                encoding="utf-8",
            )

            identifiers, completed, retained = _load_prediction_checkpoint(path)
            _rewrite_prediction_checkpoint(path, retained)
            rewritten = [
                json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines()
            ]

        self.assertEqual(identifiers, {"CASE-SUCCESS", "CASE-FAILED"})
        self.assertEqual(completed, {"CASE-SUCCESS"})
        self.assertEqual(
            [record["case_id"] for record in retained],
            ["CASE-SUCCESS"],
        )
        self.assertEqual(rewritten, retained)

    def test_resume_retries_incomplete_prediction_records(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "matching_predictions.jsonl"
            path.write_text(
                json.dumps({
                    "case_id": "CASE-INCOMPLETE",
                    "prediction": {"score": 80},
                })
                + "\n",
                encoding="utf-8",
            )

            identifiers, completed, retained = _load_prediction_checkpoint(path)

        self.assertEqual(identifiers, {"CASE-INCOMPLETE"})
        self.assertEqual(completed, set())
        self.assertEqual(retained, [])

    def test_matcher_implementation_fingerprint_is_stable_sha256(self) -> None:
        first = _matcher_implementation_sha256()
        second = _matcher_implementation_sha256()

        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)


if __name__ == "__main__":
    unittest.main()
