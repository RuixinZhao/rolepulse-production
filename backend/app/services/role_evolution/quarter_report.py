"""Describe only the observations in the two selected quarterly windows."""
from datetime import datetime, timezone


def _rate(value: float | None) -> str:
    return "无可用观测" if value is None else f"{value:.1%}"


def quarter_report(workspace: dict, role_name: str, focus_skill_id: str | None) -> dict:
    comparison = workspace["comparison"]
    previous = workspace["previous_period"] or "无基期"
    current = workspace["current_period"] or "无对比期"
    rows = workspace["skills"]
    if focus_skill_id:
        rows = [row for row in rows if row["skill_id"] == focus_skill_id]
    pair = f"{previous} → {current}"
    observations = [
        f"{row['skill']}：{_rate(row['previous_rate'])} → {_rate(row['current_rate'])}"
        for row in rows[:10]
    ]
    assessment = comparison["sample_assessment"]
    findings = [item["description"] for item in workspace["diffs"]
                if not focus_skill_id or item["skill_id"] == focus_skill_id]
    if not findings:
        findings = [assessment["message"] if not assessment["sufficient"] else "所选技能未达到变化判定门槛。"]
    samples = []
    for key, period in (("previous_sample", previous), ("current_sample", current)):
        sample = comparison.get(key) or {}
        samples.append(f"{period}：{sample.get('jd_count', 0)} 条 JD，覆盖 {sample.get('company_count', 0)} 家企业。")
    now = datetime.now(timezone.utc)
    note = "百分比为当季有效 JD 的加权提及率。同一条 JD 的同一技能计一次。"
    return {
        "id": f"evo_report_{comparison['role_id']}_{now.timestamp():.6f}",
        "title": f"{role_name}技能季度比较 · {pair}",
        "status": "ready", "generated_at": now.isoformat(), "summary": f"{pair}。{assessment['message']}",
        "sections": [
            {"id": "scope", "title": "对比季度与样本", "content": pair, "bullets": samples},
            {"id": "observations", "title": "技能提及率", "content": note,
             "bullets": observations or ["所选范围缺少可展示的技能观测。"]},
            {"id": "changes", "title": "变化判断", "content": assessment["message"], "bullets": findings},
        ],
        "highlights": findings[:5], "key_findings": findings, "evidence_notes": [note],
        "action_items": ["查看对应季度的岗位要求原文。"] if assessment["sufficient"] else ["补充对应季度的岗位 JD 后重新比较。"],
        "sample_sufficient": assessment["sufficient"], "evidence_count": comparison["evidence_count"],
        "export_status": "ready",
    }
