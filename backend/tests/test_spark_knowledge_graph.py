from __future__ import annotations

import asyncio
from datetime import date
import tempfile
from pathlib import Path
import unittest

from app.repositories.data_governance.file_knowledge_graph import (
    FileKnowledgeGraphRepository,
)
from app.services.data_governance.spark_knowledge_graph import (
    SparkRoleDraft,
    build_evidence_catalog,
    finalize_role_graph,
    select_role_candidates,
    synthesize_role_draft,
)


def governed_record(
    record_id: str,
    title: str,
    *,
    cleaning_status: str = "valid",
) -> dict:
    return {
        "id": record_id,
        "record_id": record_id,
        "normalized_title": title,
        "job_title": title,
        "company_name": "示例企业",
        "source_url": f"https://example.test/{record_id}",
        "published_at": date.today().isoformat(),
        "crawled_at": f"{date.today().isoformat()}T08:00:00+00:00",
        "compliance_status": "public_page_collected",
        "cleaning_status": cleaning_status,
        "is_latest_version": True,
        "discard_reason": None,
        "responsibilities": ["负责数据标注与质量检查"],
        "requirements": ["工作细致，能够使用标注工具"],
        "skills": ["数据标注工具"],
        "education": "专科及以上",
        "normalized_education": "大专",
        "experience_min_years": None,
        "experience_max_years": None,
        "industry": "",
    }


def draft() -> SparkRoleDraft:
    return SparkRoleDraft.model_validate(
        {
            "definition": "负责数据标注、质量检查与结果交付。",
            "experience_years_min": None,
            "experience_years_max": None,
            "education_min": "associate",
            "industries": [],
            "responsibilities": [
                {
                    "name": "执行数据标注",
                    "description": "按规则完成标注并检查结果。",
                    "evidence_ids": ["ev_000002"],
                }
            ],
            "skills": [
                {
                    "name": "数据标注工具",
                    "aliases": [],
                    "category": "tool",
                }
            ],
            "requirements": [
                {
                    "skill_name": "数据标注工具",
                    "required_level": 2,
                    "requirement_type": "required",
                    "weight": 0.8,
                    "evidence_ids": ["ev_000003"],
                }
            ],
            "prerequisites": [],
            "responsibility_skills": [
                {
                    "responsibility_name": "执行数据标注",
                    "skill_name": "数据标注工具",
                }
            ],
        }
    )


class SparkKnowledgeGraphTests(unittest.TestCase):
    def test_selects_one_candidate_per_role_and_splits_combined_titles(self):
        payload = {
            "records": [
                governed_record("doc_1", "数据标注"),
                governed_record("doc_2", "大气环境研究岗、大数据平台开发岗"),
                governed_record(
                    "doc_3",
                    "模板岗位",
                    cleaning_status="template_jd",
                ),
            ]
        }

        candidates, excluded = select_role_candidates(payload)

        self.assertEqual(
            [candidate.title for candidate in candidates],
            ["大数据平台开发岗", "大气环境研究岗", "数据标注"],
        )
        self.assertEqual(len(excluded), 1)
        self.assertEqual(excluded[0]["reason"], "cleaning_status_template_jd")

    def test_finalizer_emits_only_exact_v2_fields_and_traceable_evidence(self):
        candidate = select_role_candidates(
            {"records": [governed_record("doc_1", "数据标注")]}
        )[0][0]
        catalog = build_evidence_catalog(candidate)

        result = finalize_role_graph(
            candidate=candidate,
            catalog=catalog,
            draft=draft(),
            previous=None,
        )
        payload = result.graph.model_dump(mode="json")

        self.assertEqual(
            list(payload),
            [
                "schema_version",
                "graph_id",
                "version_meta",
                "role",
                "responsibilities",
                "skills",
                "requirements",
                "prerequisites",
                "responsibility_skills",
                "related_roles",
                "evidences",
                "emerging_metrics",
            ],
        )
        self.assertEqual(payload["schema_version"], "2.0")
        self.assertEqual(payload["version_meta"]["status"], "draft")
        self.assertEqual(result.warnings, ())
        source_excerpts = {
            item["excerpt"] for item in catalog.records
        }
        self.assertTrue(
            all(
                evidence["excerpt"] in source_excerpts
                for evidence in payload["evidences"]
            )
        )

    def test_every_sync_runs_a_second_model_professional_skill_review(self):
        candidate = select_role_candidates(
            {"records": [governed_record("doc_1", "数据标注")]}
        )[0][0]
        catalog = build_evidence_catalog(candidate)

        class CapturingClient:
            def __init__(self) -> None:
                self.user_prompts: list[str] = []

            async def generate_json(
                self,
                *,
                system_prompt: str,
                user_prompt: str,
                response_schema: dict | None = None,
            ) -> dict:
                self.user_prompts.append(user_prompt)
                return draft().model_dump(mode="json")

        client = CapturingClient()
        asyncio.run(synthesize_role_draft(client, candidate, catalog))

        self.assertEqual(len(client.user_prompts), 2)
        self.assertIn("第二次专业性清洗", client.user_prompts[0])
        self.assertIn("强制第二阶段", client.user_prompts[1])
        self.assertIn(
            "每次有新数据并执行同步时都必须重新执行",
            client.user_prompts[1],
        )
        self.assertIn("general_qualities", client.user_prompts[1])
        self.assertIn("graph_eligible", client.user_prompts[1])
        self.assertIn("不要为了让岗位进入图谱而推断技能", client.user_prompts[1])

    def test_finalizer_keeps_general_qualities_out_of_skill_relations(self):
        candidate = select_role_candidates(
            {"records": [governed_record("doc_1", "数据标注")]}
        )[0][0]
        catalog = build_evidence_catalog(candidate)
        mixed_payload = draft().model_dump(mode="json")
        mixed_payload["general_qualities"] = ["细节把控", "团队协作"]
        mixed_payload["skills"].extend(
            [
                {
                    "name": "团队协作",
                    "aliases": ["团队合作"],
                    "category": "soft_skill",
                },
                {
                    "name": "学习能力",
                    "aliases": [],
                    "category": "foundation",
                },
            ]
        )
        for name in ("团队协作", "学习能力"):
            mixed_payload["requirements"].append(
                {
                    "skill_name": name,
                    "required_level": 2,
                    "requirement_type": "required",
                    "weight": 0.5,
                    "evidence_ids": ["ev_000003"],
                }
            )
            mixed_payload["responsibility_skills"].append(
                {
                    "responsibility_name": "执行数据标注",
                    "skill_name": name,
                }
            )

        result = finalize_role_graph(
            candidate=candidate,
            catalog=catalog,
            draft=SparkRoleDraft.model_validate(mixed_payload),
            previous=None,
        ).graph

        self.assertEqual([skill.name for skill in result.skills], ["数据标注工具"])
        self.assertEqual(len(result.requirements), 1)
        self.assertEqual(len(result.responsibility_skills), 1)
        for quality in ("团队协作", "学习能力", "细节把控"):
            self.assertIn(quality, result.role.definition)

    def test_finalizer_keeps_ineligible_role_as_an_empty_audit_version(self):
        candidate = select_role_candidates(
            {"records": [governed_record("doc_1", "无专业技能岗位")]}
        )[0][0]
        catalog = build_evidence_catalog(candidate)
        ineligible = draft().model_copy(update={"graph_eligible": False})

        result = finalize_role_graph(
            candidate=candidate,
            catalog=catalog,
            draft=ineligible,
            previous=None,
        ).graph

        self.assertEqual(result.skills, [])
        self.assertEqual(result.requirements, [])
        self.assertEqual(result.prerequisites, [])
        self.assertEqual(result.responsibility_skills, [])
        self.assertGreater(len(result.responsibilities), 0)

    def test_file_store_keeps_versions_and_returns_only_latest_role(self):
        candidate = select_role_candidates(
            {"records": [governed_record("doc_1", "数据标注")]}
        )[0][0]
        catalog = build_evidence_catalog(candidate)
        first = finalize_role_graph(
            candidate=candidate,
            catalog=catalog,
            draft=draft(),
            previous=None,
        ).graph
        second_draft = draft().model_copy(
            update={"definition": "负责高质量数据标注与交付。"}
        )
        second = finalize_role_graph(
            candidate=candidate,
            catalog=catalog,
            draft=second_draft,
            previous=first,
        ).graph

        with tempfile.TemporaryDirectory() as temporary:
            repository = FileKnowledgeGraphRepository(Path(temporary))
            repository.save_many([first, second])

            self.assertEqual(len(repository.all_versions()), 2)
            self.assertEqual(repository.latest()[0].graph_id, second.graph_id)
            self.assertEqual(second.version_meta.based_on, first.graph_id)


if __name__ == "__main__":
    unittest.main()
