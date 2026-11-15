import re
from typing import Any
from uuid import uuid5, NAMESPACE_URL

from fastapi import APIRouter, Depends, Query, BackgroundTasks, File, Form, UploadFile
from fastapi.responses import JSONResponse, FileResponse
from sqlalchemy import select
from app.api.dependencies import require_roles
from app.domain.auth.models import AuthUser
from app.services.auth import ROLE_HR, ROLE_ADMIN, ROLE_EXPERT
from app.domain.talent_profile.resume import Resume
from app.domain.talent_profile.profile import ResumeProfile
from app.core.config import settings
from app.repositories.talent_profile.resume_repository import ResumeRepository
from app.integrations.storage.local_storage import LocalResumeStorage
from app.services.talent_profile.resume_service import ResumeService, ResumeUploadError
from app.services.career_path.path_service import CareerPathService
from app.services.talent_profile.resume_privacy import skill_tags
from app.services.talent_profile.profile_service import ProfileService, serialize_profile, ProfileServiceError, run_parse_task
from app.services.talent_profile.resume_privacy import shared_resume, resume_metadata, original_file, filter_report
from sqlalchemy.orm import Session

from app.api.v1.placeholders import api_error_response, api_response
from app.db.session import get_db
from app.schemas.matching_diagnosis.matching import (
    CapabilityModelUpdateRequest,
    JdAnalyzeRequest,
    TalentReportRequest,
)
from app.services.matching_diagnosis.enterprise_service import EnterpriseService
from app.services.matching_diagnosis.matching_service import MatchServiceError

organization_user = require_roles(ROLE_HR, ROLE_ADMIN, ROLE_EXPERT)
router = APIRouter(dependencies=[Depends(organization_user)])


@router.post("/jd/analyze")
async def analyze_jd(payload: JdAnalyzeRequest, session: Session = Depends(get_db), current_user: AuthUser = Depends(organization_user)) -> dict:
    return api_response(EnterpriseService(session, current_user.id).analyze_jd(payload.model_dump()))


@router.get("/candidates/ranking")
async def get_candidate_ranking(
    job_id: str = Query("role_001"), session: Session = Depends(get_db), current_user: AuthUser = Depends(organization_user)
) -> Any:
    try:
        ranking = EnterpriseService(session, current_user.id).candidate_ranking(job_id)
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(ranking)


@router.get("/capability-models/{role_id}")
async def get_capability_model(role_id: str, session: Session = Depends(get_db), current_user: AuthUser = Depends(organization_user)) -> Any:
    try:
        model = EnterpriseService(session, current_user.id).get_capability_model(role_id)
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(model.payload)


@router.put("/capability-models/{model_id}")
async def update_capability_model(
    model_id: str, payload: CapabilityModelUpdateRequest, session: Session = Depends(get_db), current_user: AuthUser = Depends(organization_user)
) -> Any:
    try:
        model = EnterpriseService(session, current_user.id).update_capability_model(model_id, payload.model_dump())
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(model.payload, message="Capability model updated")


@router.post("/capability-models/{model_id}/submit-review")
async def submit_capability_model_review(model_id: str, session: Session = Depends(get_db), current_user: AuthUser = Depends(organization_user)) -> Any:
    try:
        model = EnterpriseService(session, current_user.id).submit_review(model_id)
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(model.payload, message="Capability model submitted for review")


@router.post("/reports/talent-analysis")
async def create_talent_report(
    payload: TalentReportRequest | None = None, session: Session = Depends(get_db), current_user: AuthUser = Depends(organization_user)
) -> Any:
    try:
        report = EnterpriseService(session, current_user.id).create_report(payload.model_dump() if payload else {})
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(report.payload, message="Talent report generated")


@router.get("/reports/{report_id}")
async def get_report(report_id: str, session: Session = Depends(get_db), current_user: AuthUser = Depends(organization_user)) -> Any:
    try:
        report = EnterpriseService(session, current_user.id).get_report(report_id)
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(filter_report(session, report.payload))


@router.get("/talent-pool")
def list_talent_pool(session: Session = Depends(get_db)) -> Any:
    return _list_resumes(session, Resume.talent_pool_visible.is_(True))


@router.get("/talent-pool/{resume_id}")
def get_talent_pool_resume(resume_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        resume = shared_resume(session, resume_id)
    except ProfileServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    profile = session.scalar(select(ResumeProfile).where(ResumeProfile.resume_id == resume.id))
    return api_response({"resume": _candidate_metadata(resume, profile.basic_info if profile else None),
                         "profile": serialize_profile(profile) if profile else None})


@router.get("/talent-pool/{resume_id}/file")
def download_talent_pool_resume(resume_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        resume = shared_resume(session, resume_id)
        path = original_file(resume)
    except ProfileServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return FileResponse(path, filename=resume.original_filename, media_type="application/octet-stream",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

def _candidate_metadata(resume: Resume, basic: dict | None) -> dict:
    basic = basic or {}
    name = str(basic.get("name") or "").strip()
    title = str(basic.get("title") or "").strip()
    demo = (resume.security_scan_details or {}).get("synthetic") is True
    if demo:
        name = re.sub(r"（[高中低]匹配样本）$", "", name.removeprefix("演示·"))
        title = title.removeprefix("演示｜")
    placeholders = {"", "无", "未知", "待确认", "待确认候选人", resume.original_filename}
    return {**resume_metadata(resume), "candidate_name": "姓名待补充" if name in placeholders else name,
            "candidate_title": "" if title in placeholders else title, "is_demo": demo}


def _list_resumes(session, condition):
    rows = session.execute(select(Resume, ResumeProfile.skills, ResumeProfile.basic_info)
                           .outerjoin(ResumeProfile, ResumeProfile.resume_id == Resume.id)
                           .where(condition).order_by(Resume.created_at.desc()))
    return api_response([{**_candidate_metadata(resume, basic), "tags": skill_tags(skills)} for resume, skills, basic in rows])


def _intake_owner(user: AuthUser) -> str:
    # Keep organization uploads in a separate archive even if an account changes roles.
    return uuid5(NAMESPACE_URL, f"rolepulse:organization-intake:{user.id}").hex


def _accessible_resume(session, resume_id, user):
    resume = session.scalar(select(Resume).where(
        Resume.id == resume_id, Resume.talent_pool_visible.is_(True) | (Resume.owner_id == _intake_owner(user))))
    if resume is None:
        raise ProfileServiceError("简历不存在或授权已撤回", 404101, 404)
    return resume


def _failure(error):
    return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))


@router.get("/intake")
def list_intake(session: Session = Depends(get_db), user: AuthUser = Depends(organization_user)):
    return _list_resumes(session, Resume.owner_id == _intake_owner(user))


@router.post("/intake", status_code=202)
async def upload_intake(background: BackgroundTasks, file: UploadFile = File(...), authorized: bool = Form(False),
                        session: Session = Depends(get_db), user: AuthUser = Depends(organization_user)):
    if not authorized:
        return JSONResponse(status_code=400, content=api_error_response("请先确认已取得简历持有人授权", 400107))
    storage = LocalResumeStorage(settings.resume_storage_dir, settings.max_resume_size_bytes)
    owner = _intake_owner(user)
    try:
        resume = await ResumeService(ResumeRepository(session), storage).upload(file, owner)
        task = ProfileService(session, owner).create_parse_task(resume.id)
    except (ResumeUploadError, ProfileServiceError) as error:
        return _failure(error)
    background.add_task(run_parse_task, task.id)
    return api_response({**resume_metadata(resume), "task_id": task.id})


@router.delete("/intake/{resume_id}")
def delete_intake(resume_id: str, session: Session = Depends(get_db), user: AuthUser = Depends(organization_user)):
    try:
        path = ProfileService(session, _intake_owner(user)).delete_resume(resume_id)
    except ProfileServiceError as error:
        return _failure(error)
    LocalResumeStorage(settings.resume_storage_dir, settings.max_resume_size_bytes).delete(path)
    return api_response({"deleted": True})


@router.get("/workspace/{resume_id}")
def workspace_detail(resume_id: str, session: Session = Depends(get_db), user: AuthUser = Depends(organization_user)):
    try:
        resume = _accessible_resume(session, resume_id, user)
    except ProfileServiceError as error:
        return _failure(error)
    profile = session.scalar(select(ResumeProfile).where(ResumeProfile.resume_id == resume_id))
    return api_response({"resume": _candidate_metadata(resume, profile.basic_info if profile else None),
                         "profile": serialize_profile(profile) if profile else None})


@router.get("/workspace/{resume_id}/gap-analysis")
def gap_analysis(resume_id: str, job_id: str, weeks: int = Query(12, ge=1, le=52),
                 hours: int = Query(8, ge=1, le=80), session: Session = Depends(get_db),
                 user: AuthUser = Depends(organization_user)):
    try:
        resume = _accessible_resume(session, resume_id, user)
        profile = session.scalar(select(ResumeProfile).where(ResumeProfile.resume_id == resume.id))
        if profile is None:
            raise ProfileServiceError("请等待简历完成解析", 409101, 409)
        plan = CareerPathService(session, user.id).plan_for_profile(profile, {
            "resume_id": resume.id, "job_id": job_id, "plan_weeks": weeks, "hours_per_week": hours,
        }, organization_review=True)
    except (ProfileServiceError, MatchServiceError) as error:
        return _failure(error)
    return api_response(plan)
