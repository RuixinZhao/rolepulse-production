from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.commands import build_knowledge_graph_from_governed_jds
from app.schemas.data_governance.knowledge_graph import validate_knowledge_graph
from app.services.data_governance.governed_jd_graph_builder import (
    build_knowledge_graphs_from_governed_jds,
)


BACKEND_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = (
    BACKEND_ROOT / "config" / "knowledge-graph-role-registry.v1.json"
)
RESPONSIBILITIES = [
    "负责数据的标注、分类与整理，确保数据规范性和可用性",
    "根据项目要求完成指定数据标注任务，保障输出质量",
    "配合团队推进标注进度，按时交付阶段性成果",
    "参与标注标准的优化，提升数据处理的一致性与效率",
]
REQUIREMENT_SENTENCES = [
    "具备良好的执行能力，能按时完成分配的工作任务",
    "有团队协作意识，能够融入集体工作环境",
    "具备一定的学习能力，能快速掌握标注规则与工具使用",
    "工作细致耐心，对数据敏感，注重细节与准确性",
]
PRIMARY_RECORD_ID = "doc_0e8fc8dc5b08"
EXPECTED_EVIDENCE_IDS = [f"ev_{index:06d}" for index in range(1, 9)]
EXPECTED_ROLE_DEFINITION = (
    "负责依据项目规则完成数据标注、分类与整理，保障数据规范性、可用性、"
    "输出质量和交付进度，并参与标注标准优化。"
)
EXPECTED_RESPONSIBILITIES = [
    (
        "resp_data_annotation_organization",
        "数据标注、分类与整理",
        RESPONSIBILITIES[0],
        ("ev_000001",),
    ),
    (
        "resp_annotation_task_delivery",
        "完成数据标注任务并保障质量",
        RESPONSIBILITIES[1],
        ("ev_000002",),
    ),
    (
        "resp_annotation_progress_delivery",
        "推进标注进度并按时交付",
        RESPONSIBILITIES[2],
        ("ev_000003",),
    ),
    (
        "resp_annotation_standard_optimization",
        "优化标注标准与处理效率",
        RESPONSIBILITIES[3],
        ("ev_000004",),
    ),
]
EXPECTED_SKILLS = [
    ("skill_data_annotation", "数据标注", "domain"),
    ("skill_annotation_quality_control", "标注质量控制", "domain"),
    ("skill_task_execution", "任务执行", "soft_skill"),
    ("skill_team_collaboration", "团队协作", "soft_skill"),
    ("skill_learning_agility", "快速学习", "soft_skill"),
    ("skill_annotation_rule_application", "标注规则应用", "domain"),
    ("skill_annotation_tool_use", "数据标注工具使用", "tool"),
    ("skill_attention_to_detail", "细致与准确性", "soft_skill"),
    (
        "skill_annotation_standard_optimization",
        "标注标准优化",
        "domain",
    ),
]
EXPECTED_REQUIREMENTS = [
    (
        "req_data_annotator_data_annotation",
        "skill_data_annotation",
        2,
        1.0,
        ("ev_000001", "ev_000002"),
    ),
    (
        "req_data_annotator_annotation_quality_control",
        "skill_annotation_quality_control",
        2,
        0.95,
        ("ev_000001", "ev_000002", "ev_000004", "ev_000008"),
    ),
    (
        "req_data_annotator_task_execution",
        "skill_task_execution",
        2,
        0.85,
        ("ev_000002", "ev_000003", "ev_000005"),
    ),
    (
        "req_data_annotator_team_collaboration",
        "skill_team_collaboration",
        2,
        0.7,
        ("ev_000003", "ev_000006"),
    ),
    (
        "req_data_annotator_learning_agility",
        "skill_learning_agility",
        2,
        0.65,
        ("ev_000007",),
    ),
    (
        "req_data_annotator_annotation_rule_application",
        "skill_annotation_rule_application",
        2,
        0.85,
        ("ev_000007",),
    ),
    (
        "req_data_annotator_annotation_tool_use",
        "skill_annotation_tool_use",
        1,
        0.6,
        ("ev_000007",),
    ),
    (
        "req_data_annotator_attention_to_detail",
        "skill_attention_to_detail",
        2,
        0.9,
        ("ev_000008",),
    ),
    (
        "req_data_annotator_annotation_standard_optimization",
        "skill_annotation_standard_optimization",
        2,
        0.7,
        ("ev_000004",),
    ),
]
EXPECTED_RESPONSIBILITY_SKILLS = [
    (
        "rs_data_annotation_organization_data_annotation",
        "resp_data_annotation_organization",
        "skill_data_annotation",
    ),
    (
        "rs_data_annotation_organization_annotation_quality_control",
        "resp_data_annotation_organization",
        "skill_annotation_quality_control",
    ),
    (
        "rs_annotation_task_delivery_data_annotation",
        "resp_annotation_task_delivery",
        "skill_data_annotation",
    ),
    (
        "rs_annotation_task_delivery_annotation_quality_control",
        "resp_annotation_task_delivery",
        "skill_annotation_quality_control",
    ),
    (
        "rs_annotation_task_delivery_task_execution",
        "resp_annotation_task_delivery",
        "skill_task_execution",
    ),
    (
        "rs_annotation_task_delivery_annotation_tool_use",
        "resp_annotation_task_delivery",
        "skill_annotation_tool_use",
    ),
    (
        "rs_annotation_task_delivery_attention_to_detail",
        "resp_annotation_task_delivery",
        "skill_attention_to_detail",
    ),
    (
        "rs_annotation_progress_delivery_task_execution",
        "resp_annotation_progress_delivery",
        "skill_task_execution",
    ),
    (
        "rs_annotation_progress_delivery_team_collaboration",
        "resp_annotation_progress_delivery",
        "skill_team_collaboration",
    ),
    (
        "rs_annotation_standard_optimization_annotation_standard_optimization",
        "resp_annotation_standard_optimization",
        "skill_annotation_standard_optimization",
    ),
    (
        "rs_annotation_standard_optimization_annotation_rule_application",
        "resp_annotation_standard_optimization",
        "skill_annotation_rule_application",
    ),
    (
        "rs_annotation_standard_optimization_annotation_quality_control",
        "resp_annotation_standard_optimization",
        "skill_annotation_quality_control",
    ),
]


def _record(
    record_id: str,
    title: str,
    *,
    status: str = "valid",
    responsibilities: list[str] | None = None,
    requirements: list[str] | None = None,
    skills: list[str] | None = None,
    source_url: str | None = None,
    quality_score: float = 0.83,
) -> dict:
    return {
        "id": record_id,
        "record_id": record_id,
        "normalized_title": title,
        "cleaning_status": status,
        "is_latest_version": True,
        "compliance_status": "public_page_collected",
        "discard_reason": None,
        "responsibilities": responsibilities or [],
        "requirements": requirements or [],
        "skills": skills or [],
        "normalized_education": "大专",
        "experience_min_years": None,
        "experience_max_years": None,
        "industry": "",
        "company_name": "鞍山万叶大数据有限公司",
        "source_url": source_url or f"https://job.example.test/{record_id}",
        "published_at": "2026-07-27",
        "quality_score": quality_score,
        "content_hash": f"hash-{record_id}",
    }


def governed_payload() -> dict:
    return {
        "source_task_id": "task_test",
        "dataset_id": "dataset_test",
        "generated_at": "2026-07-27T11:13:13+00:00",
        "records": [
            _record(
                "doc_d8d8fb980635",
                "大数据开发实习生",
                status="template_jd",
                responsibilities=[
                    "实习生-大数据开发实习生-贵阳",
                    "亚信科技（中国）有限公司",
                    "工作地点：贵阳",
                ],
                requirements=[
                    "薪资：3000-4000元/月",
                    "发布时间：2026-07-27",
                ],
                source_url=(
                    "https://job.ncss.cn/student/jobs/"
                    "5uhsi4nuAj3QWuEaQK5xXu/detail.html"
                ),
            ),
            _record(
                "doc_2648f29d9af1",
                "大模型审核",
                responsibilities=[
                    "职位名称：大模型审核",
                    "公司名称：山西永正大数据科技有限公司",
                    "薪资范围：3K-6K",
                ],
                requirements=[
                    "工作地点：山西",
                    "招聘人数：1",
                    "职位详情",
                    "涉及领域",
                    "公司规模",
                    "公司网址",
                    "所在地址",
                ],
                skills=["LLM"],
                source_url=(
                    "https://job.ncss.cn/student/jobs/"
                    "7YF9dWnFF523H3uCQZ53Hf/detail.html"
                ),
                quality_score=0.8547,
            ),
            _record(
                PRIMARY_RECORD_ID,
                "数据标注",
                responsibilities=RESPONSIBILITIES,
                requirements=REQUIREMENT_SENTENCES,
                source_url=(
                    "https://job.ncss.cn/student/jobs/"
                    "AH5kMXTvrJVezNo72WkRNF/detail.html"
                ),
            ),
            _record(
                "doc_6124b1c8072e",
                "数据标注",
                status="near_duplicate",
                responsibilities=RESPONSIBILITIES,
                requirements=REQUIREMENT_SENTENCES,
                source_url=(
                    "https://job.ncss.cn/student/jobs/"
                    "WBe9uJgpfCDn8oaigfboPY/detail.html"
                ),
                quality_score=0.79,
            ),
            _record(
                "doc_7ae3fe8f9fcc",
                "大气环境研究岗、大数据平台开发岗",
                responsibilities=[
                    (
                        '{"gwzz":"开展国家级科研项目研究",'
                        '"rzzg":"硕士研究生学历，2026年应届及近两年往届毕业生",'
                        '"xzfl":"五险一金、免费住宿、定期体检、取暖补贴、'
                        '法定节假日等"}'
                    ),
                    "唐山市环境规划科学研究院（唐山市生态环境宣传教育中心）",
                    "涉及领域",
                    "公司规模",
                    "公司网址",
                    "所在地址",
                    "河北省唐山市",
                ],
                source_url=(
                    "https://job.ncss.cn/student/jobs/"
                    "F5wNgoVW6WdF2QWjfu7YrF/detail.html"
                ),
                quality_score=0.77,
            ),
        ],
        "duplicate_groups": [
            {
                "group_id": "dup_14457df7f958",
                "primary_record_id": PRIMARY_RECORD_ID,
                "record_ids": [
                    PRIMARY_RECORD_ID,
                    "doc_6124b1c8072e",
                ],
            }
        ],
    }


class GovernedJdGraphBuilderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))

    def test_builds_only_the_complete_registered_evidence_backed_draft(self):
        result = build_knowledge_graphs_from_governed_jds(
            governed_payload(),
            self.registry,
        )

        self.assertEqual(len(result.graphs), 1)
        graph = result.graphs[0]
        self.assertEqual(graph.graph_id, "data_annotator_v1")
        self.assertEqual(graph.version_meta.status, "draft")
        self.assertEqual(graph.version_meta.created_at, "2026-07-28")
        self.assertEqual(graph.role.id, "role_data_annotator")
        self.assertEqual(graph.role.name, "数据标注")
        self.assertEqual(graph.role.definition, EXPECTED_ROLE_DEFINITION)
        self.assertIsNone(graph.role.experience_years_min)
        self.assertIsNone(graph.role.experience_years_max)
        self.assertEqual(graph.role.education_min, "associate")
        self.assertEqual(graph.role.industries, [])
        self.assertEqual(len(graph.responsibilities), 4)
        self.assertEqual(len(graph.skills), 9)
        self.assertEqual(len(graph.requirements), 9)
        self.assertEqual(len(graph.responsibility_skills), 12)
        self.assertEqual(len(graph.evidences), 8)
        self.assertEqual(graph.prerequisites, [])
        self.assertEqual(graph.related_roles, [])
        self.assertIsNone(graph.emerging_metrics)

        self.assertEqual(
            [
                (
                    responsibility.id,
                    responsibility.name,
                    responsibility.description,
                    tuple(responsibility.evidence_ids),
                )
                for responsibility in graph.responsibilities
            ],
            EXPECTED_RESPONSIBILITIES,
        )
        self.assertEqual(
            [
                (skill.id, skill.name, skill.category)
                for skill in graph.skills
            ],
            EXPECTED_SKILLS,
        )
        self.assertTrue(all(skill.aliases == [] for skill in graph.skills))
        self.assertEqual(
            [
                (
                    requirement.id,
                    requirement.skill_id,
                    requirement.required_level,
                    requirement.weight,
                    tuple(requirement.evidence_ids),
                )
                for requirement in graph.requirements
            ],
            EXPECTED_REQUIREMENTS,
        )
        self.assertEqual(
            [
                (
                    relation.id,
                    relation.responsibility_id,
                    relation.skill_id,
                )
                for relation in graph.responsibility_skills
            ],
            EXPECTED_RESPONSIBILITY_SKILLS,
        )
        self.assertEqual(
            [evidence.id for evidence in graph.evidences],
            EXPECTED_EVIDENCE_IDS,
        )
        self.assertEqual(
            [evidence.excerpt for evidence in graph.evidences],
            [*RESPONSIBILITIES, *REQUIREMENT_SENTENCES],
        )
        for evidence in graph.evidences:
            self.assertEqual(evidence.company, "鞍山万叶大数据有限公司")
            self.assertEqual(evidence.observed_at, "2026-07-27")
            self.assertEqual(evidence.confidence, 0.8)
            self.assertEqual(
                evidence.source_ref,
                (
                    "https://job.ncss.cn/student/jobs/"
                    "AH5kMXTvrJVezNo72WkRNF/detail.html"
                ),
            )
            self.assertLessEqual(len(evidence.excerpt), 200)

        skill_ids = {skill.id for skill in graph.skills}
        self.assertEqual(
            {requirement.skill_id for requirement in graph.requirements},
            skill_ids,
        )
        for requirement in graph.requirements:
            self.assertEqual(requirement.role_id, graph.role.id)
            self.assertEqual(requirement.requirement_type, "required")
            self.assertTrue(requirement.evidence_ids)
        responsibility_ids = {
            responsibility.id for responsibility in graph.responsibilities
        }
        for relation in graph.responsibility_skills:
            self.assertIn(relation.responsibility_id, responsibility_ids)
            self.assertIn(relation.skill_id, skill_ids)
        self.assertEqual(
            {
                relation.responsibility_id
                for relation in graph.responsibility_skills
            },
            responsibility_ids,
        )

        _, validation = validate_knowledge_graph(
            graph.model_dump(mode="json"),
        )
        self.assertTrue(validation.is_valid)
        self.assertEqual(validation.errors, ())
        self.assertEqual(validation.warnings, ())

    def test_reports_every_record_that_is_not_promoted(self):
        result = build_knowledge_graphs_from_governed_jds(
            governed_payload(),
            self.registry,
        )

        reasons = {
            item["record_id"]: item["reason"]
            for item in result.report["excluded_records"]
        }
        self.assertEqual(
            reasons,
            {
                "doc_6124b1c8072e": "duplicate_non_primary",
                "doc_2648f29d9af1": "insufficient_semantic_content",
                "doc_7ae3fe8f9fcc": "multi_role_title_requires_split",
                "doc_d8d8fb980635": "cleaning_status_template_jd",
            },
        )
        duplicate = next(
            item
            for item in result.report["excluded_records"]
            if item["record_id"] == "doc_6124b1c8072e"
        )
        self.assertIn(
            f"dup_14457df7f958 primary={PRIMARY_RECORD_ID}",
            duplicate["detail"],
        )
        self.assertEqual(result.report["generated_graph_count"], 1)
        self.assertEqual(result.report["excluded_record_count"], 4)
        generated = result.report["generated_graphs"][0]
        self.assertEqual(
            generated["accepted_record_ids"],
            [PRIMARY_RECORD_ID],
        )
        self.assertEqual(
            generated["evidence_record_ids"],
            [PRIMARY_RECORD_ID],
        )
        self.assertEqual(generated["responsibility_count"], 4)
        self.assertEqual(generated["skill_count"], 9)
        self.assertEqual(generated["requirement_count"], 9)
        self.assertEqual(generated["prerequisite_count"], 0)
        self.assertEqual(generated["responsibility_skill_count"], 12)
        self.assertEqual(generated["related_role_count"], 0)
        self.assertEqual(generated["evidence_count"], 8)
        self.assertEqual(
            generated["source_observations"]["education"],
            ["大专"],
        )
        self.assertEqual(
            generated["validation"]["error_count"],
            0,
        )
        self.assertEqual(
            generated["validation"]["warning_count"],
            0,
        )

    def test_output_is_independent_of_input_record_order(self):
        payload = governed_payload()
        reversed_payload = deepcopy(payload)
        reversed_payload["records"].reverse()

        forward = build_knowledge_graphs_from_governed_jds(
            payload,
            self.registry,
        )
        reverse = build_knowledge_graphs_from_governed_jds(
            reversed_payload,
            self.registry,
        )

        self.assertEqual(
            forward.graphs[0].model_dump(mode="json"),
            reverse.graphs[0].model_dump(mode="json"),
        )
        self.assertEqual(forward.report, reverse.report)

    def test_requires_explicit_compliance_and_latest_version_gates(self):
        payload = governed_payload()
        primary = next(
            item
            for item in payload["records"]
            if item["record_id"] == PRIMARY_RECORD_ID
        )
        primary["compliance_status"] = "authorization_unknown"

        result = build_knowledge_graphs_from_governed_jds(
            payload,
            self.registry,
        )

        self.assertEqual(result.graphs, ())
        excluded = {
            item["record_id"]: item["reason"]
            for item in result.report["excluded_records"]
        }
        self.assertEqual(
            excluded[PRIMARY_RECORD_ID],
            "compliance_status_not_allowed",
        )

        primary["compliance_status"] = "public_page_collected"
        primary.pop("is_latest_version")
        result = build_knowledge_graphs_from_governed_jds(
            payload,
            self.registry,
        )
        excluded = {
            item["record_id"]: item["reason"]
            for item in result.report["excluded_records"]
        }
        self.assertEqual(
            excluded[PRIMARY_RECORD_ID],
            "latest_version_not_confirmed",
        )

    def test_rejects_registry_entries_that_reuse_a_graph_id(self):
        registry = deepcopy(self.registry)
        duplicate = deepcopy(registry["roles"][0])
        duplicate["source_title"] = "另一个岗位"
        duplicate["role"]["name"] = "另一个岗位"
        registry["roles"].append(duplicate)

        with self.assertRaisesRegex(ValueError, "duplicate graph_id"):
            build_knowledge_graphs_from_governed_jds(
                governed_payload(),
                registry,
            )

    def test_rejects_an_inconsistent_duplicate_group(self):
        payload = governed_payload()
        payload["duplicate_groups"][0]["primary_record_id"] = "doc_missing"

        with self.assertRaisesRegex(
            ValueError,
            "does not contain its primary record",
        ):
            build_knowledge_graphs_from_governed_jds(
                payload,
                self.registry,
            )

    def test_cli_writes_a_valid_graph_and_conversion_report(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "governed_jds.json"
            output_dir = root / "graphs"
            report_path = root / "conversion_report.json"
            input_path.write_text(
                json.dumps(governed_payload(), ensure_ascii=False),
                encoding="utf-8",
            )

            exit_code = build_knowledge_graph_from_governed_jds.main(
                [
                    str(input_path),
                    "--registry",
                    str(REGISTRY_PATH),
                    "--output-dir",
                    str(output_dir),
                    "--report",
                    str(report_path),
                ]
            )

            self.assertEqual(exit_code, 0)
            graph_path = output_dir / "data_annotator_v1.json"
            self.assertTrue(graph_path.exists())
            self.assertTrue(report_path.exists())
            graph, validation = validate_knowledge_graph(
                json.loads(graph_path.read_text(encoding="utf-8"))
            )
            self.assertIsNotNone(graph)
            self.assertTrue(validation.is_valid)
            self.assertEqual(validation.errors, ())
            self.assertEqual(validation.warnings, ())
            assert graph is not None
            self.assertEqual(graph.role.education_min, "associate")
            self.assertEqual(len(graph.responsibilities), 4)
            self.assertEqual(len(graph.skills), 9)
            self.assertEqual(len(graph.requirements), 9)
            self.assertEqual(len(graph.responsibility_skills), 12)
            self.assertEqual(
                [evidence.id for evidence in graph.evidences],
                EXPECTED_EVIDENCE_IDS,
            )
            self.assertEqual(graph.prerequisites, [])
            self.assertEqual(graph.related_roles, [])
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["generated_graph_count"], 1)
            self.assertEqual(report["excluded_record_count"], 4)
            self.assertEqual(
                report["generated_graphs"][0]["validation"]["warning_count"],
                0,
            )

    def test_cli_rejects_duplicate_json_keys(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "governed_jds.json"
            input_path.write_text(
                '{"records":[],"records":[]}',
                encoding="utf-8",
            )

            exit_code = build_knowledge_graph_from_governed_jds.main(
                [
                    str(input_path),
                    "--registry",
                    str(REGISTRY_PATH),
                    "--output-dir",
                    str(root / "graphs"),
                    "--report",
                    str(root / "report.json"),
                ]
            )

            self.assertEqual(exit_code, 2)
            self.assertFalse((root / "graphs").exists())
            self.assertFalse((root / "report.json").exists())


if __name__ == "__main__":
    unittest.main()
