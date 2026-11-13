from __future__ import annotations

from copy import deepcopy
import unittest

from app.schemas.data_governance.knowledge_graph import (
    JobKnowledgeGraph,
    KnowledgeGraphValidationError,
    validate_knowledge_graph,
)


def valid_graph() -> dict:
    return {
        "schema_version": "2.0",
        "graph_id": "backend_engineer_v1",
        "version_meta": {
            "content_version": 1,
            "based_on": None,
            "status": "published",
            "created_at": "2026-07-24",
            "effective_from": "2026-07-24",
            "change_summary": [],
        },
        "role": {
            "id": "role_backend_engineer",
            "type": "role",
            "name": "后端工程师",
            "definition": "负责服务端应用与 API 的设计、开发和维护。",
            "experience_years_min": 1,
            "experience_years_max": 3,
            "education_min": "bachelor",
            "industries": ["互联网"],
        },
        "responsibilities": [
            {
                "id": "resp_api_development",
                "type": "responsibility",
                "name": "设计与实现后端 API",
                "description": "负责接口设计、开发、联调和维护。",
                "evidence_ids": ["ev_000001"],
            }
        ],
        "skills": [
            {
                "id": "skill_python",
                "type": "skill",
                "name": "Python",
                "aliases": ["Python3"],
                "category": "programming_language",
            },
            {
                "id": "skill_fastapi",
                "type": "skill",
                "name": "FastAPI",
                "aliases": [],
                "category": "framework",
            },
        ],
        "requirements": [
            {
                "id": "req_backend_engineer_python",
                "role_id": "role_backend_engineer",
                "skill_id": "skill_python",
                "required_level": 3,
                "requirement_type": "required",
                "weight": 1.0,
                "evidence_ids": ["ev_000001"],
            }
        ],
        "prerequisites": [
            {
                "id": "pre_python_fastapi",
                "from_skill_id": "skill_python",
                "to_skill_id": "skill_fastapi",
                "evidence_ids": [],
            }
        ],
        "responsibility_skills": [
            {
                "id": "rs_api_development_python",
                "responsibility_id": "resp_api_development",
                "skill_id": "skill_python",
            }
        ],
        "related_roles": [
            {
                "id": "rel_backend_engineer_platform_engineer",
                "from_role_id": "role_backend_engineer",
                "to_role_id": "role_platform_engineer",
                "relation_type": "similar_to",
                "similarity": 0.72,
                "note": "技能栈高度重叠。",
                "evidence_ids": [],
            }
        ],
        "evidences": [
            {
                "id": "ev_000001",
                "source_type": "jd",
                "source_ref": "jd_2026_001873",
                "company": "某云服务企业",
                "observed_at": "2026-06-30",
                "stance": "support",
                "excerpt": "熟练掌握 Python，能够独立完成后端接口开发。",
                "confidence": 0.9,
            }
        ],
        "emerging_metrics": None,
    }


def issue_codes(report, severity: str) -> set[str]:
    return {
        issue.code for issue in report.issues if issue.severity == severity
    }


class KnowledgeGraphStructureTests(unittest.TestCase):
    def test_complete_v2_document_is_strictly_parsed(self):
        graph, report = validate_knowledge_graph(valid_graph())

        self.assertIsInstance(graph, JobKnowledgeGraph)
        self.assertTrue(report.is_valid)
        self.assertEqual(report.errors, ())
        self.assertEqual(report.warnings, ())
        self.assertEqual(graph.version_meta.created_at, "2026-07-24")

    def test_every_top_level_field_is_required(self):
        for field_name in valid_graph():
            with self.subTest(field=field_name):
                payload = valid_graph()
                del payload[field_name]

                graph, report = validate_knowledge_graph(payload)

                self.assertIsNone(graph)
                self.assertFalse(report.is_valid)
                self.assertIn(
                    f"/{field_name}",
                    {issue.path for issue in report.errors},
                )

    def test_extra_fields_are_forbidden_at_every_level(self):
        payload = valid_graph()
        payload["unexpected"] = True
        payload["role"]["unexpected"] = True

        graph, report = validate_knowledge_graph(payload)

        self.assertIsNone(graph)
        self.assertEqual(len(report.errors), 2)
        self.assertEqual(
            {issue.path for issue in report.errors},
            {"/unexpected", "/role/unexpected"},
        )

    def test_strict_types_enums_ranges_and_iso_dates_are_enforced(self):
        cases = [
            ("/schema_version", lambda value: value.__setitem__("schema_version", "1.0")),
            (
                "/requirements/0/required_level",
                lambda value: value["requirements"][0].__setitem__(
                    "required_level", "3"
                ),
            ),
            (
                "/requirements/0/required_level",
                lambda value: value["requirements"][0].__setitem__(
                    "required_level", 5
                ),
            ),
            (
                "/requirements/0/weight",
                lambda value: value["requirements"][0].__setitem__("weight", 1.1),
            ),
            (
                "/skills/0/category",
                lambda value: value["skills"][0].__setitem__(
                    "category", "language"
                ),
            ),
            (
                "/version_meta/created_at",
                lambda value: value["version_meta"].__setitem__(
                    "created_at", "2026-02-30"
                ),
            ),
            (
                "/evidences/0/excerpt",
                lambda value: value["evidences"][0].__setitem__(
                    "excerpt", "文" * 201
                ),
            ),
            (
                "/evidences/0/company",
                lambda value: value["evidences"][0].__setitem__(
                    "company", "   "
                ),
            ),
            (
                "/role/name",
                lambda value: value["role"].__setitem__("name", "   "),
            ),
        ]
        for expected_path, mutate in cases:
            with self.subTest(path=expected_path):
                payload = valid_graph()
                mutate(payload)

                graph, report = validate_knowledge_graph(payload)

                self.assertIsNone(graph)
                self.assertIn(
                    expected_path,
                    {issue.path for issue in report.errors},
                )

    def test_invalid_id_prefixes_and_experience_range_are_rejected(self):
        prefix_payload = valid_graph()
        prefix_payload["skills"][0]["id"] = "Skill-Python"
        graph, report = validate_knowledge_graph(prefix_payload)
        self.assertIsNone(graph)
        self.assertIn("/skills/0/id", {issue.path for issue in report.errors})

        range_payload = valid_graph()
        range_payload["role"]["experience_years_min"] = 5
        range_payload["role"]["experience_years_max"] = 2
        graph, report = validate_knowledge_graph(range_payload)
        self.assertIsNone(graph)
        self.assertIn("/role", {issue.path for issue in report.errors})


class KnowledgeGraphSemanticTests(unittest.TestCase):
    def test_version_role_and_relation_ids_follow_canonical_names(self):
        payload = valid_graph()
        payload["graph_id"] = "backend_engineer_v2"
        payload["version_meta"]["content_version"] = 3
        payload["version_meta"]["based_on"] = "backend_engineer_v9"
        payload["role"]["id"] = "role_backend_developer"
        payload["requirements"][0]["id"] = "req_wrong_name"

        graph, report = validate_knowledge_graph(payload)

        self.assertIsNotNone(graph)
        self.assertTrue(
            {
                "KG_CONTENT_VERSION_MISMATCH",
                "KG_GRAPH_ROLE_MISMATCH",
                "KG_PREVIOUS_VERSION_MISMATCH",
                "KG_ROLE_REF_MISMATCH",
                "KG_NON_CANONICAL_RELATION_ID",
            }.issubset(issue_codes(report, "error"))
        )

    def test_hard_semantic_errors_are_accumulated(self):
        payload = valid_graph()
        payload["skills"].append(deepcopy(payload["skills"][0]))
        payload["requirements"].append(
            {
                "id": "req_backend_engineer_unknown",
                "role_id": "role_backend_engineer",
                "skill_id": "skill_unknown",
                "required_level": 2,
                "requirement_type": "optional",
                "weight": 0.4,
                "evidence_ids": ["ev_999999"],
            }
        )
        payload["responsibility_skills"].append(
            {
                "id": "rs_unknown_fastapi",
                "responsibility_id": "resp_unknown",
                "skill_id": "skill_fastapi",
            }
        )
        payload["prerequisites"].append(
            {
                "id": "pre_fastapi_fastapi",
                "from_skill_id": "skill_fastapi",
                "to_skill_id": "skill_fastapi",
                "evidence_ids": [],
            }
        )

        graph, report = validate_knowledge_graph(payload)

        self.assertIsNotNone(graph)
        self.assertFalse(report.is_valid)
        self.assertTrue(
            {
                "KG_DUPLICATE_ID",
                "KG_SKILL_REF_NOT_FOUND",
                "KG_EVIDENCE_REF_NOT_FOUND",
                "KG_RESPONSIBILITY_REF_NOT_FOUND",
                "KG_PREREQUISITE_SELF_LOOP",
            }.issubset(issue_codes(report, "error"))
        )
        with self.assertRaises(KnowledgeGraphValidationError) as raised:
            report.raise_for_errors()
        self.assertIs(raised.exception.report, report)

    def test_duplicate_relation_combinations_are_not_silently_deduplicated(self):
        payload = valid_graph()
        duplicate = deepcopy(payload["requirements"][0])
        duplicate["id"] = "req_backend_engineer_python_duplicate"
        payload["requirements"].append(duplicate)

        graph, report = validate_knowledge_graph(payload)

        self.assertIsNotNone(graph)
        self.assertIn("KG_DUPLICATE_RELATION", issue_codes(report, "error"))

    def test_prerequisites_must_be_a_dag(self):
        payload = valid_graph()
        payload["prerequisites"].append(
            {
                "id": "pre_fastapi_python",
                "from_skill_id": "skill_fastapi",
                "to_skill_id": "skill_python",
                "evidence_ids": [],
            }
        )

        graph, report = validate_knowledge_graph(payload)

        self.assertIsNotNone(graph)
        cycles = [
            issue
            for issue in report.errors
            if issue.code == "KG_PREREQUISITE_CYCLE"
        ]
        self.assertEqual(len(cycles), 1)
        self.assertEqual(
            set(cycles[0].context["cycle"]),
            {"skill_python", "skill_fastapi"},
        )

    def test_change_target_needs_only_a_skill_prefix(self):
        payload = valid_graph()
        payload["graph_id"] = "backend_engineer_v2"
        payload["version_meta"] = {
            "content_version": 2,
            "based_on": "backend_engineer_v1",
            "status": "draft",
            "created_at": "2026-07-25",
            "effective_from": None,
            "change_summary": [
                {
                    "change_type": "removed",
                    "target_skill_id": "skill_removed_from_current_version",
                    "note": "该技能已从本版本移除。",
                    "evidence_ids": ["ev_000001"],
                }
            ],
        }

        graph, report = validate_knowledge_graph(payload)

        self.assertIsNotNone(graph)
        self.assertNotIn("KG_SKILL_REF_NOT_FOUND", issue_codes(report, "error"))
        self.assertTrue(report.is_valid)

    def test_external_related_role_does_not_need_a_local_node(self):
        graph, report = validate_knowledge_graph(valid_graph())

        self.assertIsNotNone(graph)
        self.assertEqual(graph.related_roles[0].to_role_id, "role_platform_engineer")
        self.assertTrue(report.is_valid)

    def test_all_five_normative_warnings_are_non_blocking(self):
        payload = valid_graph()
        payload["requirements"][0]["evidence_ids"] = []
        payload["skills"].append(
            {
                "id": "skill_unused",
                "type": "skill",
                "name": "未使用技能",
                "aliases": [],
                "category": "domain",
            }
        )
        payload["responsibilities"].append(
            {
                "id": "resp_unlinked",
                "type": "responsibility",
                "name": "尚未关联的职责",
                "description": "等待技能标注。",
                "evidence_ids": [],
            }
        )
        payload["evidences"].append(
            {
                "id": "ev_000002",
                "source_type": "report",
                "source_ref": "report_2",
                "company": None,
                "observed_at": "2026-07-01",
                "stance": "support",
                "excerpt": "这条证据尚未被引用。",
                "confidence": 0.7,
            }
        )
        payload["emerging_metrics"] = {
            "first_seen_at": "2025-11-01",
            "growth_rate": -0.1,
            "independent_company_count": 12,
            "independent_source_count": 5,
            "valid_jd_count": 87,
            "novelty": 0.66,
            "stage": "emerging",
            "confidence": 0.81,
        }

        graph, report = validate_knowledge_graph(payload)

        self.assertIsNotNone(graph)
        self.assertTrue(report.is_valid)
        self.assertEqual(
            issue_codes(report, "warning"),
            {
                "KGW_REQUIRED_WITHOUT_EVIDENCE",
                "KGW_ORPHAN_SKILL",
                "KGW_UNREFERENCED_EVIDENCE",
                "KGW_RESPONSIBILITY_WITHOUT_SKILL",
                "KGW_PUBLISHED_EMERGING_ROLE",
            },
        )
        self.assertEqual(len(report.warnings), 5)
        report.raise_for_errors()


if __name__ == "__main__":
    unittest.main()
