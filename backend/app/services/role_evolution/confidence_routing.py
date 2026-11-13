"""Advisory confidence routing for temporal signals; never publishes by itself."""
import math
from typing import Any

AUTO_CONFIDENCE_THRESHOLD = 0.90
MIN_EVIDENCE = 5
MIN_COMPANIES = 3
MIN_SOURCES = 2


def assess_change(change: dict[str, Any], summary: dict[str, Any], sample: dict[str, Any]) -> dict[str, Any]:
    reasons: list[str] = []
    try:
        confidence = float(change.get("confidence"))
    except (ValueError, TypeError):
        confidence = float("nan")
    if not math.isfinite(confidence) or not AUTO_CONFIDENCE_THRESHOLD <= confidence <= 1:
        reasons.append("置信度不足或无效")
    evidence_ids = change.get("evidence_ids") or []
    evidence_map = change.get("evidence_record_ids") or {}
    record_ids = {str(evidence_map.get(value) or "") for value in evidence_ids}
    record_ids.discard("")
    if len(record_ids) < MIN_EVIDENCE:
        reasons.append("可追溯的不同记录不足 5 条")
    if int(change.get("company_count") or 0) < MIN_COMPANIES:
        reasons.append("独立企业不足 3 家")
    if not sample.get("sufficient"):
        reasons.append("当前窗口样本覆盖不足")
    if int((summary.get("current") or {}).get("source_count") or 0) < MIN_SOURCES:
        reasons.append("当前窗口来源不足 2 个")
    if not (summary.get("previous") or {}).get("raw_jd_count"):
        reasons.append("缺少上一窗口样本")
    if change.get("change_kind") == "remove":
        reasons.append("未检出不等于技能消失，需人工核验")
    if change.get("change_kind") not in {"add", "enhance", "decrease", "remove"}:
        reasons.append("不支持的变化类型")
    return {
        "skill_id": change.get("skill_id"),
        "skill": change.get("skill"),
        "confidence": confidence if math.isfinite(confidence) else None,
        "eligible_for_automation": not reasons,
        "reasons": reasons,
        "actual_action": "pending_review",
    }
