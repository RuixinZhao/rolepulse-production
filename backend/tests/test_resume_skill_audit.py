from __future__ import annotations

from unittest.mock import MagicMock

from app.domain.matching_diagnosis.models import Job, JobVersion
from app.domain.talent_profile.profile import ResumeProfile, SkillCatalog
from app.domain.talent_profile.resume import Resume
from app.services.career_path.path_service import CareerPathService
from app.services.matching_diagnosis.matching_service import MatchEngine
from app.services.talent_profile.profile_service import (
    ProfileService,
    _apply_skill_directory,
    _build_profile,
)


def _catalog() -> SkillCatalog:
    return SkillCatalog(
        id="skill_python",
        name="Python",
        aliases=["Py"],
        category="Programming",
        difficulty=2,
        estimated_hours=20,
    )


def test_explicit_unknown_skills_are_candidates_and_keep_versions_and_slashes() -> None:
    profile = _build_profile(
        "专业技能\n熟悉NCCL、CUDA、C++、C++17、HTTP/HTTPS，能够完成开发。\n"
        "项目经历\n1. 平台\n项目角色：开发\n技术栈：UnclaimedDependency\n"
        "项目描述：设备通信。\n我在项目中使用Airflow完成专项验证。",
        [],
    )
    skills = {s["name"]: s for s in profile["skills"]}
    assert {"NCCL", "CUDA", "C++", "C++17", "HTTP/HTTPS", "Airflow"} <= skills.keys()
    assert "UnclaimedDependency" not in skills
    assert skills["NCCL"]["skill_id"] is None
    assert skills["NCCL"]["review_status"] == "needs_evidence"
    assert skills["NCCL"]["evidence_items"][0]["source_location"]["line"] == 2


def test_negative_declarations_and_empty_explicit_section_do_not_add_skills() -> None:
    profile = _build_profile(
        "专业技能\n熟悉Python，尚未学习Java、Fortran。\n掌握团队协作、项目管理。\n"
        "自我评价\n我没有学习COBOL。", [_catalog()],
    )
    assert [s["name"] for s in profile["skills"]] == ["Python"]
    empty = _build_profile("专业技能\n项目经历\n技术栈：Python", [_catalog()])
    assert empty["skills"] == []


def test_rule_extraction_keeps_category_mentions_and_multiple_evidence_lines() -> None:
    payload = _build_profile(
        "Advanced Python developer\nBuilt a Python platform for production\nUsed Python for data pipelines",
        [_catalog()],
    )

    extracted = payload["skills"][0]
    assert extracted["category"] == "Programming"
    assert extracted["directory_category"] == "编程语言"
    assert extracted["original_mentions"] == ["Python"]
    assert extracted["extraction_source"] == "rules"
    assert extracted["review_status"] == "needs_evidence"
    assert extracted["proficiency"] == "aware"
    assert extracted["level"] == "了解"
    assert extracted["level_basis"] == "mention_inferred"
    assert 1 <= len(extracted["evidence_items"]) <= 3
    assert all(item["source_location"]["line"] for item in extracted["evidence_items"])


def test_skill_directory_keeps_two_levels_and_separates_evidence() -> None:
    payload = {
        "skills": [
            {
                "name": "C++",
                "category": "programming_language",
                "evidence_items": [
                    {"id": "ev-1", "description": "熟悉 C++ 面向对象编程"},
                    {
                        "id": "ev-2", "description": "使用 C++ 完成服务开发",
                        "project_id": "project-1", "project_name": "HTTP 服务器",
                    },
                ],
            },
            {
                "name": "团队协作",
                "category": "soft_skill",
                "evidence_items": [{"id": "ev-3", "description": "协调组员工作"}],
            },
        ]
    }

    _apply_skill_directory(payload)

    assert [skill["name"] for skill in payload["skills"]] == ["C++"]
    assert payload["skills"][0]["directory_category"] == "编程语言"
    assert [item["id"] for item in payload["skills"][0]["evidence_groups"]["resume_evidence"]] == ["ev-1"]
    assert [item["id"] for item in payload["skills"][0]["evidence_groups"]["project_evidence"]] == ["ev-2"]


def test_simple_proficiency_uses_project_evidence_and_expert_actions() -> None:
    from app.services.talent_profile.profile_service import _assign_proficiency_levels

    payload = {
        "skills": [
            {"name": "SQL", "evidence_items": []},
            {"name": "Python", "evidence_items": [{"project_id": "project-1", "description": "使用 Python 完成接口开发"}]},
            {"name": "Redis", "evidence_items": [{"project_id": "project-2", "description": "主导 Redis 缓存架构优化"}]},
        ]
    }

    _assign_proficiency_levels(payload)

    assert [(item["proficiency"], item["level"]) for item in payload["skills"]] == [
        ("aware", "了解"),
        ("familiar", "熟悉"),
        ("expert", "精通"),
    ]


def test_rule_profile_assigns_familiar_level_from_extracted_project() -> None:
    payload = _build_profile(
        "项目经历\n2025.01 - 2025.06 智能问答系统 后端开发\n"
        "应用技术：Python、FastAPI\n主要工作：使用 Python 完成接口开发\n教育经历",
        [_catalog()],
    )

    python_skill = payload["skills"][0]
    assert python_skill["proficiency"] == "familiar"
    assert python_skill["level"] == "熟悉"
    assert python_skill["evidence_items"][0]["project_name"] == "智能问答系统"


def test_rule_extraction_keeps_school_and_degree_on_the_same_education_row() -> None:
    payload = _build_profile(
        "教育经历\n2020.09 - 2023.05 XX大学（985） 软件工程 工程硕士\n"
        "2016.09 - 2020.06 YY大学 计算机科学与技术 工学学士\n工作经历\n"
        "某公司招聘要求硕士及以上学历",
        [_catalog()],
    )

    education = payload["education"]
    assert len(education) == 2
    assert education[0]["school"] == "XX大学"
    assert education[0]["degree_level"] == "硕士"
    assert education[0]["degree_label"] == "工程硕士"
    assert education[0]["school_tags"] == ["985"]
    assert education[1]["school"] == "YY大学"
    assert payload["basic_info"]["education_level"] == "硕士"


def test_rule_extraction_rejects_template_name_and_extracts_visual_education_rows() -> None:
    payload = _build_profile(
        "name 应聘职位：后端研发工程师 个人照片\n"
        "教育背景\n"
        "2020.09 - 2023.05 xx大学（985） xxxxxx 工程硕士\n"
        "2016.09 - 2020.05 xx大学（985） xxxxxx 工学学士\n"
        "专业技能",
        [_catalog()],
    )

    assert payload["basic_info"]["name"] == "无"
    assert payload["basic_info"]["title"] == "后端研发工程师"
    assert [item["degree_label"] for item in payload["education"]] == ["工程硕士", "工学学士"]


def test_profile_can_be_confirmed_with_pending_skills() -> None:
    session = MagicMock()
    service = ProfileService(session, "owner")
    profile = ResumeProfile(
        id="profile-1",
        resume_id="resume-1",
        owner_id="owner",
        skills=[{"name": "Python", "status": "pending", "review_status": "pending"}],
        revision=1,
        confirmed=False,
    )
    resume = Resume(
        id="resume-1",
        owner_id="owner",
        original_filename="resume.pdf",
        stored_path="resume.pdf",
        content_type="application/pdf",
        size_bytes=1,
        sha256="hash",
        status="parsed",
    )
    service.get_profile = lambda _resume_id: profile  # type: ignore[method-assign]
    service._resume = lambda _resume_id: resume  # type: ignore[method-assign]

    confirmed = service.confirm("resume-1")

    assert confirmed.confirmed is True
    assert confirmed.revision == 2
    assert resume.status == "confirmed"
    session.commit.assert_called_once()


def test_matching_excludes_rejected_skills_and_caps_pending_evidence() -> None:
    session = MagicMock()
    session.scalars.return_value = []
    engine = MatchEngine(session)
    job = Job(id="job-1", name="Backend Engineer", industry="Technology")
    version = JobVersion(
        id="version-1",
        job_id="job-1",
        version="1",
        requirements=[
            {
                "skill_id": "skill_python",
                "name": "Python",
                "requirement": "required",
                "level_required": "intermediate",
                "importance": 1,
            },
            {
                "skill_id": "skill_sql",
                "name": "SQL",
                "requirement": "optional",
                "level_required": "intermediate",
                "importance": 1,
            },
        ],
    )
    profile = {
        "skills": [
            {
                "skill_id": "skill_python",
                "name": "Python",
                "status": "rejected",
                "review_status": "rejected",
                "proficiency": "advanced",
                "evidence_strength": 1,
                "last_used": "2026-08",
            },
            {
                "skill_id": "skill_sql",
                "name": "SQL",
                "status": "pending",
                "review_status": "pending",
                "proficiency": "advanced",
                "evidence_strength": 0.95,
                "last_used": "2026-08",
            },
        ],
        "projects": [],
        "industries": ["Technology"],
    }

    result = engine.evaluate(profile, job, version)
    assessments = {item["skill_id"]: item for item in result["assessments"]}

    assert assessments["skill_python"]["category"] == "missing"
    assert assessments["skill_sql"]["evidence_strength"] == 0.35
    assert assessments["skill_sql"]["category"] == "insufficient_evidence"
    assert result["data_quality"]["excluded_skill_count"] == 1


def test_career_path_profile_ignores_rejected_skills() -> None:
    profile = ResumeProfile(
        id="profile-1",
        resume_id="resume-1",
        owner_id="owner",
        skills=[
            {"name": "Python", "status": "confirmed", "review_status": "confirmed"},
            {"name": "SQL", "status": "rejected", "review_status": "rejected"},
        ],
        projects=[],
        industries=[],
    )

    result = CareerPathService._profile_dict(profile)

    assert [item["name"] for item in result["skills"]] == ["Python"]
