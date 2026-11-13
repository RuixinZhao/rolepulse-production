"""Capture server-side radar sources when an application is submitted."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from app.core.config import Settings
from app.services.auth import AuthError
from app.services.emerging_role_radar.agent import prepare_candidate, read_report
from app.services.emerging_role_radar.candidate_catalog import EmergingRoleCandidateCatalog
from app.services.emerging_role_radar.recruitment_evidence import build_recruitment_evidence


def capture_radar_source(settings: Settings, candidate_id: str) -> dict[str, Any]:
    catalog = EmergingRoleCandidateCatalog.from_path(
        settings.governed_jds_path, cutoff=date.fromisoformat(settings.emerging_role_cutoff_date),
    )
    role = next((item for item in catalog.candidates if item.id == candidate_id), None)
    if role is None:
        raise AuthError("来源候选岗位不存在或已不在雷达中，请返回雷达重新选择", 404303, 404)
    candidate = prepare_candidate(role.summary(), role.detail())
    evidence = build_recruitment_evidence(settings.governed_jds_path, candidate)
    evidence["statistics"]["first_observed_at"] = role.first_observed_at.isoformat()
    evidence["statistics"]["first_observed_basis"] = "all_dated_local_history_including_duplicates"
    try:
        analysis = read_report(settings, candidate_id)
    except (OSError, ValueError):
        analysis = None
    return {
        "schema_version": "role-application-radar-source.v1",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "candidate_id": candidate_id,
        "candidate": role.summary(),
        "recruitment_evidence": evidence,
        "analysis": analysis,
        "analysis_status": "cached" if analysis else "unavailable",
        "note": "提交时由服务端采集；招聘记录及模型结论仍需专家审核。分析未缓存时不会虚构结果。",
    }
