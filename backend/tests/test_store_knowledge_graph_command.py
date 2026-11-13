from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

from app.commands import store_knowledge_graph


def valid_graph_document() -> dict:
    return {
        "schema_version": "2.0",
        "graph_id": "backend_engineer_v1",
        "version_meta": {
            "content_version": 1,
            "based_on": None,
            "status": "draft",
            "created_at": "2026-07-24",
            "effective_from": None,
            "change_summary": [],
        },
        "role": {
            "id": "role_backend_engineer",
            "type": "role",
            "name": "后端工程师",
            "definition": "负责服务端应用与 API 的设计、开发和维护。",
            "experience_years_min": None,
            "experience_years_max": None,
            "education_min": None,
            "industries": [],
        },
        "responsibilities": [],
        "skills": [],
        "requirements": [],
        "prerequisites": [],
        "responsibility_skills": [],
        "related_roles": [],
        "evidences": [],
        "emerging_metrics": None,
    }


class StoreKnowledgeGraphCommandTests(unittest.TestCase):
    def _run(
        self,
        source: str,
        *arguments: str,
    ) -> tuple[int, dict, Mock]:
        with TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "graph.json"
            path.write_text(source, encoding="utf-8")

            printed: list[dict] = []
            driver_factory = Mock(
                side_effect=AssertionError(
                    "--validate-only must not connect to Neo4j"
                )
            )
            fake_database_module = ModuleType("app.db.neo4j")
            fake_database_module.create_neo4j_driver = driver_factory

            with (
                patch.dict(
                    sys.modules,
                    {"app.db.neo4j": fake_database_module},
                ),
                patch.object(
                    store_knowledge_graph,
                    "_print_result",
                    side_effect=lambda value, **_: printed.append(value),
                ),
            ):
                exit_code = store_knowledge_graph.main(
                    [str(path), *arguments]
                )

        self.assertEqual(len(printed), 1)
        return exit_code, printed[0], driver_factory

    def test_validate_only_accepts_a_valid_document_without_neo4j(self):
        source = json.dumps(valid_graph_document(), ensure_ascii=False)

        exit_code, result, driver_factory = self._run(
            source,
            "--validate-only",
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(result["status"], "valid")
        self.assertTrue(result["valid"])
        self.assertEqual(result["error_count"], 0)
        driver_factory.assert_not_called()

    def test_validate_only_reports_structural_errors_without_neo4j(self):
        document = valid_graph_document()
        del document["role"]

        exit_code, result, driver_factory = self._run(
            json.dumps(document, ensure_ascii=False),
            "--validate-only",
        )

        self.assertEqual(exit_code, 2)
        self.assertEqual(result["status"], "invalid")
        self.assertFalse(result["valid"])
        self.assertIn(
            "KG_STRUCTURE_INVALID",
            {issue["code"] for issue in result["issues"]},
        )
        driver_factory.assert_not_called()

    def test_validate_only_rejects_duplicate_json_keys_before_validation(self):
        source = '{"schema_version":"2.0","schema_version":"2.0"}'

        exit_code, result, driver_factory = self._run(
            source,
            "--validate-only",
        )

        self.assertEqual(exit_code, 2)
        self.assertEqual(result["status"], "invalid")
        self.assertFalse(result["valid"])
        self.assertEqual(result["issues"][0]["code"], "KG_JSON_INVALID")
        self.assertIn("JSON 属性重复：schema_version", result["issues"][0]["message"])
        driver_factory.assert_not_called()

    def test_warnings_as_errors_rejects_a_valid_graph_without_neo4j(self):
        document = deepcopy(valid_graph_document())
        document["skills"] = [
            {
                "id": "skill_python",
                "type": "skill",
                "name": "Python",
                "aliases": [],
                "category": "programming_language",
            }
        ]

        exit_code, result, driver_factory = self._run(
            json.dumps(document, ensure_ascii=False),
            "--validate-only",
            "--warnings-as-errors",
        )

        self.assertEqual(exit_code, 2)
        self.assertEqual(result["status"], "rejected_by_warning_policy")
        self.assertFalse(result["accepted"])
        self.assertTrue(result["valid"])
        self.assertEqual(result["error_count"], 0)
        self.assertGreater(result["warning_count"], 0)
        self.assertIn(
            "KGW_ORPHAN_SKILL",
            {issue["code"] for issue in result["issues"]},
        )
        driver_factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
