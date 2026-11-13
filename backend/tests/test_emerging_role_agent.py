from __future__ import annotations

import asyncio
from datetime import date
import json
from pathlib import Path

from app.core.config import Settings
from app.services.emerging_role_radar.agent import EmergingRoleRadarAgent
from app.services.emerging_role_radar.knowledge_base import RoleKnowledgeBase
from app.services.emerging_role_radar.recruitment_evidence import (
    build_recruitment_evidence,
)


class ScoringSpark:
    def __init__(
        self,
        *,
        name: float = 0.65,
        responsibility: float = 0.55,
        capability: float = 0.5,
        judgement: str = "candidate_new_combination",
    ) -> None:
        self._scores = (name, responsibility, capability)
        self._judgement = judgement

    async def generate_json(self, **_: object) -> dict:
        name, responsibility, capability = self._scores
        return {
            "candidates": [
                {
                    "document_id": "intelligent_data_engineer_v1",
                    "name_similarity": name,
                    "responsibility_similarity": responsibility,
                    "capability_similarity": capability,
                    "judgement": self._judgement,
                }
            ]
        }


class HallucinatingSpark:
    async def generate_json(self, **_: object) -> dict:
        return {
            "candidates": [
                {
                    "document_id": "unknown_role_v1",
                    "name_similarity": 1,
                    "responsibility_similarity": 1,
                    "capability_similarity": 1,
                    "judgement": "same_role",
                }
            ]
        }


def _candidate(
    *,
    name: str = "具身智能数据工程师",
    responsibilities: list[str] | None = None,
    capabilities: list[str] | None = None,
) -> dict:
    skill_values = capabilities or [
        "Python",
        "Pandas",
        "ROS2 通信机制",
        "机器人数据采集",
        "仿真数据清洗",
        "VLA 数据闭环",
    ]
    responsibility_values = responsibilities or [
        "建设机器人真机数据采集流程",
        "治理仿真与轨迹数据质量",
        "维护 VLA 训练、评测与反馈闭环",
    ]
    skill_features = [
        {
            "id": f"skill_{index}",
            "name": value,
            "kind": "skill",
            "evidence_ids": ["ev_candidate"],
        }
        for index, value in enumerate(skill_values, 1)
    ]
    responsibility_features = [
        {
            "id": f"resp_{index}",
            "name": value,
            "description": value,
            "kind": "responsibility",
            "evidence_ids": ["ev_candidate"],
        }
        for index, value in enumerate(responsibility_values, 1)
    ]
    return {
        "id": "role_candidate",
        "name": name,
        "definition": name,
        "first_seen_at": "2026-01-01",
        "last_seen_at": "2026-08-01",
        "growth_rate": 1.48,
        "core_skills": skill_values,
        "core_responsibilities": responsibility_values,
        "core_features": skill_features + responsibility_features,
        "evidence_ids": ["ev_candidate"],
        "profile_source": "radar_role_record",
    }


def _agent() -> EmergingRoleRadarAgent:
    settings = Settings(spark_api_password="")
    return EmergingRoleRadarAgent(
        settings,
        RoleKnowledgeBase.from_paths(settings.emerging_role_rag_path),
    )


def test_spark_scores_three_dimensions_and_selects_highest_role() -> None:
    report = asyncio.run(_agent().analyze(_candidate(), client=ScoringSpark()))

    assert report["schema_version"] == "emerging-role-agent.v3"
    assert report["agent"]["mode"] == "spark_similarity"
    assert report["comparison"]["baseline_role"]["name"] == "智能数据工程师"
    assert report["comparison"]["similarity_analysis"]["candidates"][0][
        "overall_similarity"
    ] == 0.55
    assert report["comparison"]["newness"]["primary_signal"] == "hybrid"
    assert "ROS2 通信机制" in {
        item["name"] for item in report["comparison"]["skills"]["added"]
    }


def test_only_name_differs_is_not_a_new_role() -> None:
    report = asyncio.run(
        _agent().analyze(
            _candidate(
                name="智慧数据工程师",
                responsibilities=[
                    "通用数据采集与处理",
                    "数据质量管理",
                    "训练与评测数据维护",
                ],
                capabilities=[
                    "Python",
                    "Pandas",
                    "SQL",
                    "数据管道",
                    "数据质量管理",
                    "数据集评测",
                ],
            ),
            client=ScoringSpark(name=0.6, responsibility=1, capability=1),
        )
    )

    classification = report["comparison"]["classification"]
    assert classification["status"] == "rename_only"
    assert classification["is_new_role"] is False
    assert classification["review_required"] is False
    assert "not_new_role" in classification["decision_tags"]


def test_one_of_responsibility_and_capability_differs_requires_review() -> None:
    report = asyncio.run(
        _agent().analyze(
            _candidate(
                responsibilities=["机器人轨迹数据闭环"],
                capabilities=[
                    "Python",
                    "Pandas",
                    "SQL",
                    "数据管道",
                    "数据质量管理",
                    "数据集评测",
                ],
            ),
            client=ScoringSpark(
                name=0.7,
                responsibility=0.35,
                capability=1,
                judgement="candidate_specialization",
            ),
        )
    )

    classification = report["comparison"]["classification"]
    assert classification["status"] == "single_dimension_change"
    assert classification["is_new_role"] is None
    assert classification["review_required"] is True
    assert "capability_same" in classification["decision_tags"]
    assert "场景专业化" in classification["model_judgement"]
    assert "model_candidate_specialization" in classification["decision_tags"]


def test_low_similarity_returns_no_similar_old_role() -> None:
    report = asyncio.run(
        _agent().analyze(
            _candidate(),
            client=ScoringSpark(name=0.1, responsibility=0.1, capability=0.1),
        )
    )

    assert report["comparison"]["baseline_role"] is None
    assert report["comparison"]["classification"]["status"] == "no_similar_role"
    assert report["comparison"]["classification"]["review_required"] is True


def test_unknown_model_document_is_rejected() -> None:
    report = asyncio.run(
        _agent().analyze(_candidate(), client=HallucinatingSpark())
    )

    assert report["agent"]["mode"] == "deterministic_fallback"
    assert report["agent"]["hallucination_guard"]["passed"] is False
    assert "unknown_role_v1" not in {
        item["document_id"]
        for item in report["comparison"]["similarity_analysis"]["candidates"]
    }


def test_rag_document_is_stored_as_name_responsibility_capability() -> None:
    settings = Settings(spark_api_password="")
    retrieval = RoleKnowledgeBase.from_paths(settings.emerging_role_rag_path).retrieve(
        role_name="具身智能数据工程师",
        skills=["Python", "ROS2"],
        responsibilities=["机器人数据采集"],
    )
    profile = retrieval[0]["document"].profile()

    assert profile["role_name_text"] == "智能数据工程师"
    assert profile["responsibilities"][0]["description"]
    assert profile["capabilities"][0]["name"]


def test_governed_jd_keeps_company_and_full_role_fields(tmp_path: Path) -> None:
    data_path = tmp_path / "governed_jds.json"
    data_path.write_text(
        json.dumps(
            {
                "records": [
                    {
                        "record_id": "doc_1",
                        "company_name": "示例科技",
                        "job_title": "AI数据运营工程师",
                        "normalized_title": "AI数据运营工程师",
                        "source_name": "企业官网",
                        "source_url": "https://example.com/jobs/1",
                        "published_at": "2026-08-01",
                        "city": "上海",
                        "responsibilities": ["建设 AI 数据质量闭环"],
                        "requirements": ["熟练使用 Python"],
                        "skills": ["Python", "数据质量"],
                        "salary": "20K-30K",
                        "education": "本科及以上",
                        "experience_label": "3-5年",
                        "raw_text": "岗位：AI数据运营工程师\n要求：熟练使用 Python",
                    },
                    {
                        "record_id": "doc_future",
                        "company_name": "未来科技",
                        "job_title": "AI数据运营工程师",
                        "normalized_title": "AI数据运营工程师",
                        "source_name": "企业官网",
                        "published_at": "2027-01-01",
                        "responsibilities": ["建设未来数据闭环"],
                        "requirements": [f"完整要求 {index}" for index in range(10)],
                        "skills": ["Python"],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    evidence = build_recruitment_evidence(
        data_path,
        _candidate(
            name="AI数据运营工程师",
            responsibilities=["建设 AI 数据质量闭环"],
            capabilities=["Python", "数据质量"],
        ),
        today=date(2026, 8, 11),
    )

    assert evidence["direct_jd_count"] == 1
    assert {company["name"] for company in evidence["companies"]} == {
        "示例科技",
    }
    postings_by_id = {item["id"]: item for item in evidence["job_postings"]}
    assert postings_by_id["doc_1"]["responsibilities"] == [
        "建设 AI 数据质量闭环"
    ]
    assert postings_by_id["doc_1"]["capabilities"] == ["Python", "数据质量"]
    assert postings_by_id["doc_1"]["salary"] == "20K-30K"
    assert postings_by_id["doc_1"]["raw_text"].startswith("岗位：")
    assert "doc_future" not in postings_by_id
    assert evidence["statistics"]["first_observed_at"] == "2026-08-01"
    assert evidence["statistics"]["last_observed_at"] == "2026-08-01"
    assert evidence["statistics"]["future_date_count"] == 0
