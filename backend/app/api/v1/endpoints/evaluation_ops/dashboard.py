from collections import Counter
from datetime import date
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.placeholders import api_response
from app.core.config import settings
from app.db.session import get_db
from app.domain.emerging_role_radar.models import RoleApplication
from app.domain.matching_diagnosis.models import Job, JobVersion
from app.domain.talent_profile.profile import SkillCatalog
from app.services.data_governance.library_overview import get_active_evidence_overview, get_jd_overview
from app.services.emerging_role_radar.candidate_catalog import EmergingRoleCandidateCatalog, load_governed_records
from app.services.emerging_role_radar.display_title import readable_title

router = APIRouter()
logger = logging.getLogger(__name__)


def _radar_snapshot() -> dict[str, Any] | None:
    try:
        records = load_governed_records(settings.governed_jds_path, strict=True)
        catalog = EmergingRoleCandidateCatalog(
            records, cutoff=date.fromisoformat(settings.emerging_role_cutoff_date), today=date.today()
        )
    except (OSError, ValueError):
        logger.warning("Dashboard radar snapshot unavailable")
        return None
    roles = []
    monthly: Counter[date] = Counter()
    for role in catalog.candidates:
        monthly[role.first_observed_at.replace(day=1)] += 1
        display_name, tags = readable_title(role.name, (str(row.get("job_title") or "") for row in role.records))
        roles.append({
            "id": role.id, "name": role.name, "display_name": display_name, "tags": tags,
            "first_seen_at": role.first_observed_at.isoformat(),
            "last_observed_at": max(str(row["published_at"]).strip()[:10] for row in role.records),
            "effective_jd_count": len(role.records),
            "company_count": _distinct(role.records, "company_name"),
            "source_count": _distinct(role.records, "source_name"),
        })

    trends = []
    if monthly:
        month = min(monthly)
        while month <= max(monthly):
            trends.append({"date": month.strftime("%Y-%m"), "value": monthly[month], "series": "首次观察岗位"})
            month = date(month.year + month.month // 12, month.month % 12 + 1, 1)
    return {"roles": roles, "trends": trends, "record_count": len(records), "cutoff": catalog.cutoff.isoformat()}


def _distinct(records: tuple[dict[str, Any], ...], field: str) -> int:
    values = {str(row.get(field) or "").strip().casefold() for row in records}
    return len(values - {"", "unknown", "未知", "企业未披露", "来源未披露"})


@router.get("/summary")
def get_summary(session: Session = Depends(get_db)) -> Any:
    jd = get_jd_overview() or {}
    evidence = get_active_evidence_overview() or {}
    radar = _radar_snapshot()
    last_published = session.scalar(select(func.max(JobVersion.published_at)))
    return api_response({
        "jd_total": jd.get("total"), "jd_valid": jd.get("valid"),
        "jd_duplicate": jd.get("duplicate"), "jd_company_count": jd.get("company_count"),
        "jd_source_count": jd.get("source_count"),
        "job_count": session.scalar(select(func.count(Job.id)).where(Job.active)),
        "skill_count": session.scalar(select(func.count(SkillCatalog.id))),
        "evidence_count": evidence.get("total"), "evidence_scored": evidence.get("scored"),
        "evidence_midpoint_count": evidence.get("midpoint_count"),
        "evidence_verbatim_count": evidence.get("verbatim_count"),
        "evidence_average": float(evidence["average"]) if evidence.get("average") is not None else None,
        "emerging_role_count": len(radar["roles"]) if radar is not None else None,
        "pending_review_count": session.scalar(
            select(func.count(RoleApplication.id)).where(RoleApplication.status == "submitted")
        ),
        "radar": radar,
        "jd_parse_accuracy": None, "resume_parse_accuracy": None,
        "matching_accuracy": None, "unit_test_coverage": None,
        "last_updated_at": last_published.isoformat() if last_published else None,
    })


@router.get("/trends")
def get_trends() -> Any:
    radar = _radar_snapshot()
    if radar is None:
        raise HTTPException(status_code=503, detail="岗位雷达数据暂不可用")
    return api_response(radar["trends"])


@router.get("/recent-events")
def get_recent_events(session: Session = Depends(get_db)) -> Any:
    rows = session.execute(
        select(Job, JobVersion).join(JobVersion, JobVersion.job_id == Job.id)
        .where(Job.active, JobVersion.published_at.is_not(None))
        .order_by(JobVersion.published_at.desc(), JobVersion.id.desc()).limit(5)
    )
    return api_response([{
        "id": f"dashboard_event_{version.id}", "module": "role_evolution",
        "title": f"{job.name} · {version.version}", "summary": "岗位版本发布记录",
        "severity": "info", "created_at": version.published_at.isoformat(),
    } for job, version in rows])
