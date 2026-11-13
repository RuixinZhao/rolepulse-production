from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, FileResponse
from sqlalchemy import select
from app.api.dependencies import require_roles
from app.domain.auth.models import AuthUser
from app.services.auth import ROLE_HR, ROLE_ADMIN, ROLE_EXPERT
from app.domain.talent_profile.resume import Resume
from app.domain.talent_profile.profile import ResumeProfile
from app.services.talent_profile.profile_service import serialize_profile, ProfileServiceError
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
    resumes = session.scalars(select(Resume).where(Resume.talent_pool_visible.is_(True)).order_by(Resume.created_at.desc()))
    return api_response([resume_metadata(resume) for resume in resumes])


@router.get("/talent-pool/{resume_id}")
def get_talent_pool_resume(resume_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        resume = shared_resume(session, resume_id)
    except ProfileServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    profile = session.scalar(select(ResumeProfile).where(ResumeProfile.resume_id == resume.id))
    return api_response({"resume": resume_metadata(resume), "profile": serialize_profile(profile) if profile else None})


@router.get("/talent-pool/{resume_id}/file")
def download_talent_pool_resume(resume_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        resume = shared_resume(session, resume_id)
        path = original_file(resume)
    except ProfileServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return FileResponse(path, filename=resume.original_filename, media_type="application/octet-stream",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
