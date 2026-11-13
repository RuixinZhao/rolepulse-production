from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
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

router = APIRouter()


@router.post("/jd/analyze")
async def analyze_jd(payload: JdAnalyzeRequest, session: Session = Depends(get_db)) -> dict:
    return api_response(EnterpriseService(session).analyze_jd(payload.model_dump()))


@router.get("/candidates/ranking")
async def get_candidate_ranking(
    job_id: str = Query("role_001"), session: Session = Depends(get_db)
) -> Any:
    try:
        ranking = EnterpriseService(session).candidate_ranking(job_id)
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(ranking)


@router.get("/capability-models/{role_id}")
async def get_capability_model(role_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        model = EnterpriseService(session).get_capability_model(role_id)
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(model.payload)


@router.put("/capability-models/{model_id}")
async def update_capability_model(
    model_id: str, payload: CapabilityModelUpdateRequest, session: Session = Depends(get_db)
) -> Any:
    try:
        model = EnterpriseService(session).update_capability_model(model_id, payload.model_dump())
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(model.payload, message="Capability model updated")


@router.post("/capability-models/{model_id}/submit-review")
async def submit_capability_model_review(model_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        model = EnterpriseService(session).submit_review(model_id)
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(model.payload, message="Capability model submitted for review")


@router.post("/reports/talent-analysis")
async def create_talent_report(
    payload: TalentReportRequest | None = None, session: Session = Depends(get_db)
) -> Any:
    try:
        report = EnterpriseService(session).create_report(payload.model_dump() if payload else {})
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(report.payload, message="Talent report generated")


@router.get("/reports/{report_id}")
async def get_report(report_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        report = EnterpriseService(session).get_report(report_id)
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(report.payload)
