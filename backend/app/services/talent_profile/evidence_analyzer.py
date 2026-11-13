from __future__ import annotations

import re
from typing import Any


RULE_VERSION = "evidence-gate-1.0"
GRADE_WEIGHT = {"S": 1.0, "A": 0.85, "B": 0.65, "C": 0.35, "D": 0.0, "R": 0.4}
SUPPORT_BY_GRADE = {
    "S": "strong",
    "A": "strong",
    "B": "medium",
    "C": "weak",
    "D": "unsupported",
    "R": "review",
}

_CONTRIBUTION = re.compile(
    r"负责|主导|设计|实现|开发|构建|优化|训练|搭建|维护|独立|完成|参与|协助",
    re.I,
)
_OUTCOME = re.compile(
    r"提升|降低|减少|达到|完成|交付|上线|发布|通过|准确率|召回率|响应时间|测试|"
    r"\d+(?:\.\d+)?\s*(?:%|条|万|个|秒|ms|小时|天|项)",
    re.I,
)
_EXTERNAL = re.compile(
    r"https?://|github|gitlab|专利|证书|获奖|测试报告|验收报告|线上地址|演示地址",
    re.I,
)


def _model_value(model_assessment: dict[str, Any] | None, key: str) -> str:
    if not model_assessment:
        return ""
    value = model_assessment.get(key)
    return value if isinstance(value, str) else ""


def analyze_evidence(
    *,
    skill_name: str,
    evidence_text: str,
    source_section: str,
    source_location: dict[str, Any] | None,
    project_id: str | None,
    verification_status: str = "self_reported",
    model_assessment: dict[str, Any] | None = None,
    model_version: str | None = None,
) -> dict[str, Any]:
    """Create an explainable gate grade without exposing a fake precise score."""
    text = evidence_text.strip()
    in_project = bool(project_id) or source_section == "项目经历"
    has_contribution = bool(_CONTRIBUTION.search(text))
    has_outcome = bool(_OUTCOME.search(text))
    has_external = bool(_EXTERNAL.search(text))
    traceable = bool(source_location and source_location.get("line"))
    direct_mention = skill_name.lower() in text.lower()

    if not text:
        rule_grade = "D"
    elif in_project and direct_mention and has_contribution and has_outcome and has_external:
        rule_grade = "S"
    elif in_project and direct_mention and has_contribution and has_outcome:
        rule_grade = "A"
    elif in_project and direct_mention and has_contribution:
        rule_grade = "B"
    elif direct_mention:
        rule_grade = "C"
    else:
        rule_grade = "D"

    model_support = _model_value(model_assessment, "support")
    model_contribution = _model_value(model_assessment, "contribution")
    model_outcome = _model_value(model_assessment, "outcome")
    model_summary = _model_value(model_assessment, "summary")[:160]
    model_available = model_support in {"direct", "partial", "indirect", "unsupported"}

    strong_rule_support = rule_grade in {"S", "A", "B"}
    conflict = model_available and (
        (strong_rule_support and model_support == "unsupported")
        or (rule_grade == "D" and model_support == "direct")
    )
    if conflict:
        grade = "R"
    else:
        grade = rule_grade
        if model_available and in_project:
            if model_support == "direct" and model_contribution == "clear":
                if model_outcome in {"specific", "verified"} and grade in {"B", "C", "D"}:
                    grade = "A"
                elif grade in {"C", "D"}:
                    grade = "B"
            elif model_support == "indirect" and grade in {"A", "B"}:
                grade = "B"

    summary_by_grade = {
        "S": "项目中直接使用，职责和成果明确，并有外部验证材料",
        "A": "项目中直接使用，个人职责明确，并提供具体成果",
        "B": "存在直接项目应用，但贡献或成果信息不完整",
        "C": "简历提到该技能，但缺少充分的项目应用证据",
        "D": "证据缺少对技能的直接提及或项目应用，不足以支持这项技能",
        "R": "规则与大模型判断不一致，需要人工复核",
    }
    rule_checks = [
        {"key": "project_context", "label": "来自具体项目", "met": in_project},
        {"key": "skill_mentioned", "label": "证据文本提到该技能", "met": direct_mention},
        {"key": "direct_mention", "label": "直接关联目标技能", "met": direct_mention},
        {"key": "contribution", "label": "个人贡献明确", "met": has_contribution},
        {"key": "outcome", "label": "包含成果或交付", "met": has_outcome},
        {"key": "traceable", "label": "可以定位简历原文", "met": traceable},
        {"key": "external", "label": "具有外部验证材料", "met": has_external},
    ]
    agreement = "needs_review" if conflict else ("consistent" if model_available else "rules_only")
    return {
        "grade": grade,
        "support_level": SUPPORT_BY_GRADE[grade],
        "verification_status": verification_status,
        "summary": summary_by_grade[grade],
        "rule_result": {
            "grade": rule_grade,
            "checks": rule_checks,
            "version": RULE_VERSION,
        },
        "model_result": {
            "status": "available" if model_available else "unavailable",
            "support": model_support or None,
            "contribution": model_contribution or None,
            "outcome": model_outcome or None,
            "summary": model_summary or None,
            "version": model_version if model_available else None,
        },
        "agreement": agreement,
        "internal_weight": GRADE_WEIGHT[grade],
    }


def attach_evidence_analyses(
    payload: dict[str, Any],
    *,
    model_assessments: dict[str, dict[str, Any]] | None = None,
    model_version: str | None = None,
) -> None:
    projects = payload.get("projects") or []
    # Rule-detected candidate projects must not upgrade evidence grades.
    projects_by_id = {
        project.get("id"): project
        for project in projects
        if isinstance(project, dict) and project.get("id") and not project.get("candidate")
    }
    model_assessments = model_assessments or {}

    for skill in payload.get("skills") or []:
        skill_id = str(skill.get("skill_id") or skill.get("id") or "")
        model_assessment = model_assessments.get(skill_id) or model_assessments.get(
            str(skill.get("name") or "")
        )
        items = skill.get("evidence_items") or []
        if not items and skill.get("evidence"):
            items = [{
                "id": f"evidence_{skill_id}",
                "description": skill["evidence"],
                "source_section": "简历原文",
                "source_location": None,
                "project_id": None,
                "project_name": None,
                "verification_status": "self_reported",
            }]

        for item in items:
            project = projects_by_id.get(item.get("project_id"))
            if project:
                item["project_name"] = project.get("name")
                item["source_section"] = "项目经历"
            elif item.get("project_id"):
                # Candidate or unavailable projects cannot act as evidence anchors.
                item["project_id"] = None
                item["project_name"] = None
            verification = item.get("verification_status") or "self_reported"
            item["verification_status"] = verification
            item["strength_analysis"] = analyze_evidence(
                skill_name=str(skill.get("name") or ""),
                evidence_text=str(item.get("description") or ""),
                source_section=str(item.get("source_section") or "简历原文"),
                source_location=item.get("source_location"),
                project_id=item.get("project_id"),
                verification_status=verification,
                model_assessment=model_assessment,
                model_version=model_version,
            )

        skill["evidence_items"] = items
        if items:
            strongest = max(
                (item["strength_analysis"] for item in items),
                key=lambda item: GRADE_WEIGHT[item["grade"]],
            )
            skill["evidence_analysis"] = strongest
            skill["evidence_grade"] = strongest["grade"]
            skill["support_level"] = strongest["support_level"]
            skill["verification_status"] = strongest["verification_status"]
            skill["evidence_strength"] = strongest["internal_weight"]
