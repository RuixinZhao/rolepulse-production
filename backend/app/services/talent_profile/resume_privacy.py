"""Owner-controlled sharing; archived reports cannot bypass current consent."""
from copy import deepcopy
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import settings
from app.domain.talent_profile.resume import Resume
from app.domain.talent_profile.profile import ResumeProfile
from app.domain.matching_diagnosis.models import TalentReport
from app.services.talent_profile.profile_service import ProfileServiceError


def resume_metadata(resume: Resume) -> dict:
    return {"resume_id": resume.id, "filename": resume.original_filename,
            "original_filename": resume.original_filename, "status": resume.status,
            "storage_policy": resume.storage_policy, "talent_pool_visible": resume.talent_pool_visible,
            "original_file_retained": resume.original_file_retained,
            "created_at": resume.created_at.isoformat(), "updated_at": resume.updated_at.isoformat()}


def skill_tags(skills: list | None) -> list[str]:
    by_name = {}
    for skill in skills or []:
        if not isinstance(skill, dict) or "rejected" in (skill.get("status"), skill.get("review_status")):
            continue
        name = str(skill.get("name") or "").strip()
        if not name or len(name) > 48:
            continue
        key = name.casefold()
        rank = (skill.get("review_status") == "confirmed" or skill.get("status") == "confirmed",
                bool(skill.get("evidence") or skill.get("block_id")))
        if key not in by_name or rank > by_name[key][0]:
            by_name[key] = (rank, name)
    return [name for _, name in sorted(by_name.values(), key=lambda item: item[0], reverse=True)[:5]]


def shared_resume(session: Session, resume_id: str) -> Resume:
    resume = session.scalar(select(Resume).where(Resume.id == resume_id, Resume.talent_pool_visible.is_(True)))
    if resume is None:
        raise ProfileServiceError("Resume not found", 404101, 404)
    return resume


def archive_path(resume: Resume) -> Path:
    root = settings.resume_storage_dir.resolve()
    path = Path(resume.stored_path).resolve()
    if not path.is_relative_to(root):
        # Migrated archives may retain an old absolute path in the database.
        path = (root / resume.id / ("original" + Path(resume.original_filename).suffix.lower())).resolve()
    if not path.is_relative_to(root):
        raise ProfileServiceError("Invalid resume archive path", 404104, 404)
    return path


def original_file(resume: Resume) -> Path:
    path = archive_path(resume)
    if not resume.original_file_retained or not path.is_file():
        raise ProfileServiceError("原始文件未留存，请重新上传；已有解析结果仍保留", 404104, 404)
    return path


def filter_report(session: Session, payload: dict) -> dict:
    result = deepcopy(payload)
    visible = dict(session.execute(select(ResumeProfile.id, Resume.id).join(Resume, Resume.id == ResumeProfile.resume_id).where(Resume.talent_pool_visible.is_(True))).all())
    result["ranking"] = [row for row in result.get("ranking", [])
                         if row.get("id") in visible and row.get("resume_id") == visible[row["id"]]]
    _report_totals(result)
    return result


def _report_totals(payload: dict) -> None:
    ranking = payload.get("ranking", [])
    payload["candidate_count"] = len(ranking)
    payload["summary"] = {"average_match_score": round(sum(row.get("match_score", 0) for row in ranking) / len(ranking), 1) if ranking else 0,
                          "high_potential_count": sum(row.get("match_score", 0) >= 75 for row in ranking)}


def remove_from_reports(session: Session, resume_id: str) -> None:
    profile_id = session.scalar(select(ResumeProfile.id).where(ResumeProfile.resume_id == resume_id))
    for report in session.scalars(select(TalentReport)):
        payload = deepcopy(report.payload)
        rows = payload.get("ranking", [])
        retained = [row for row in rows if row.get("resume_id") != resume_id and (not profile_id or row.get("id") != profile_id)]
        if len(rows) != len(retained):
            payload["ranking"] = retained
            _report_totals(payload)
            report.payload = payload
