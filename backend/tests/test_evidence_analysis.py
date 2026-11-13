from app.services.talent_profile.evidence_analyzer import analyze_evidence


def test_gate_grade_uses_project_contribution_and_outcome() -> None:
    analysis = analyze_evidence(
        skill_name="Python",
        evidence_text="负责使用 Python 构建评测模块，完成 120 条测试并将召回率提升至 86%。",
        source_section="项目经历",
        source_location={"line": 18},
        project_id="project_001",
        model_assessment={
            "support": "direct",
            "contribution": "clear",
            "outcome": "specific",
            "summary": "Python 用于项目核心评测任务。",
        },
        model_version="test-model",
    )

    assert analysis["grade"] == "A"
    assert analysis["support_level"] == "strong"
    assert analysis["agreement"] == "consistent"
    assert analysis["model_result"]["status"] == "available"


def test_skill_list_mention_remains_weak_without_project_context() -> None:
    analysis = analyze_evidence(
        skill_name="Python",
        evidence_text="熟悉 Python",
        source_section="技能清单",
        source_location={"line": 4},
        project_id=None,
    )

    assert analysis["grade"] == "C"
    assert analysis["support_level"] == "weak"
    assert analysis["internal_weight"] == 0.35


def test_rule_model_conflict_requires_review() -> None:
    analysis = analyze_evidence(
        skill_name="Python",
        evidence_text="负责使用 Python 开发数据平台并完成上线验收。",
        source_section="项目经历",
        source_location={"line": 9},
        project_id="project_002",
        model_assessment={
            "support": "unsupported",
            "contribution": "unclear",
            "outcome": "none",
            "summary": "原文无法支持该技能。",
        },
        model_version="test-model",
    )

    assert analysis["grade"] == "R"
    assert analysis["agreement"] == "needs_review"


from app.services.talent_profile.evidence_analyzer import attach_evidence_analyses


def test_project_context_without_skill_mention_is_not_strong_evidence() -> None:
    analysis = analyze_evidence(
        skill_name="Java",
        evidence_text="负责构建数据平台并完成上线验收，全站搜索响应时间降低 40%。",
        source_section="项目经历",
        source_location={"line": 12},
        project_id="project_003",
    )

    assert analysis["grade"] == "D"
    check_keys = {check["key"] for check in analysis["rule_result"]["checks"]}
    assert "skill_mentioned" in check_keys
    skill_check = next(c for c in analysis["rule_result"]["checks"] if c["key"] == "skill_mentioned")
    assert skill_check["met"] is False


def test_direct_mention_without_project_context_stays_weak() -> None:
    analysis = analyze_evidence(
        skill_name="Java",
        evidence_text="熟悉 Java，负责构建数据平台并完成上线验收。",
        source_section="简历原文",
        source_location={"line": 5},
        project_id=None,
    )

    assert analysis["grade"] == "C"
    assert analysis["support_level"] in {"medium", "weak", "unsupported"}


def test_candidate_projects_do_not_upgrade_evidence() -> None:
    payload = {
        "projects": [
            {
                "id": "project_candidate",
                "name": "数据平台",
                "candidate": True,
                "source": "rules",
            }
        ],
        "skills": [
            {
                "id": "skill_python",
                "skill_id": "skill_python",
                "name": "Python",
                "evidence": "负责使用 Python 构建数据平台并完成上线验收。",
                "evidence_items": [
                    {
                        "id": "evidence_1",
                        "description": "负责使用 Python 构建数据平台并完成上线验收。",
                        "source_section": "简历原文",
                        "source_location": {"line": 3},
                        "project_id": "project_candidate",
                        "project_name": "数据平台",
                        "verification_status": "self_reported",
                    }
                ],
            }
        ],
    }
    attach_evidence_analyses(payload)
    item = payload["skills"][0]["evidence_items"][0]
    assert item["project_id"] is None
    assert item["project_name"] is None
    assert item["source_section"] == "简历原文"
    # Direct mention only -> C, never upgraded by a rule-detected candidate.
    assert payload["skills"][0]["evidence_grade"] == "C"


def test_llm_projects_still_anchor_evidence() -> None:
    payload = {
        "projects": [
            {
                "id": "project_llm",
                "name": "知识库问答系统",
                "candidate": False,
                "source": "llm",
            }
        ],
        "skills": [
            {
                "id": "skill_python",
                "skill_id": "skill_python",
                "name": "Python",
                "evidence": "负责使用 Python 构建评测模块，完成 120 条测试并将召回率提升至 86%。",
                "evidence_items": [
                    {
                        "id": "evidence_1",
                        "description": "负责使用 Python 构建评测模块，完成 120 条测试并将召回率提升至 86%。",
                        "source_section": "简历原文",
                        "source_location": {"line": 3},
                        "project_id": "project_llm",
                        "project_name": "知识库问答系统",
                        "verification_status": "self_reported",
                    }
                ],
            }
        ],
    }
    attach_evidence_analyses(payload)
    item = payload["skills"][0]["evidence_items"][0]
    assert item["project_id"] == "project_llm"
    assert item["source_section"] == "项目经历"
    assert payload["skills"][0]["evidence_grade"] == "A"
