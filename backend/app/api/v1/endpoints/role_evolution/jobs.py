from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.v1.placeholders import api_error_response, api_response
from app.db.session import get_db
from app.services.role_evolution.evolution_service import RoleEvolutionService, RoleEvolutionServiceError
from app.core.config import settings
from app.repositories.data_governance.role_normalization import RoleNormalizationRepository

router = APIRouter()


@router.get("")
def list_jobs(session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).list_jobs())
    except RoleEvolutionServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))


def _normalization_repository() -> RoleNormalizationRepository:
    if not settings.governance_storage_database_url:
        raise RuntimeError("GOVERNANCE_STORAGE_DATABASE_URL is required")
    return RoleNormalizationRepository(settings.governance_storage_database_url)


@router.get("/normalization/summary")
def get_role_normalization_summary() -> Any:
    return api_response(_normalization_repository().summary())


@router.get("/normalization/candidates")
def get_role_normalization_candidates(limit: int = 100) -> Any:
    return api_response(_normalization_repository().candidates(limit))


@router.get("/normalization/unassigned-clusters")
def get_unassigned_role_clusters(limit: int = 200) -> Any:
    return api_response(_normalization_repository().unassigned_clusters(limit))


@router.post("/normalization/demo-triage")
def triage_role_normalization_for_demo(payload: dict[str, Any]) -> Any:
    return api_response(_normalization_repository().triage_for_demo(
        keep_unassigned_clusters=int(payload.get("keep_unassigned_clusters", 30)),
        keep_pending_assignments=int(payload.get("keep_pending_assignments", 20)),
        execute=bool(payload.get("execute", False)),
    ))


@router.post("/normalization/bootstrap")
def bootstrap_standard_roles(payload: dict[str, Any], session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(
            RoleEvolutionService(session).bootstrap_roles(int(payload.get("min_records") or 2)),
            message="Standard roles initialized from governed JDs",
        )
    except RoleEvolutionServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))


@router.post("/normalization/consolidate")
def consolidate_standard_roles(session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(
            RoleEvolutionService(session).consolidate_roles(),
            message="Recruiting-title variants consolidated into standard roles",
        )
    except RoleEvolutionServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))


@router.post("/normalization/assignments/{assignment_id}/review")
def review_role_assignment(assignment_id: str, payload: dict[str, Any]) -> Any:
    try:
        return api_response(_normalization_repository().review(
            assignment_id,
            str(payload.get("decision") or ""),
            bool(payload.get("promote_alias", False)),
        ))
    except (KeyError, ValueError) as error:
        return JSONResponse(status_code=400, content=api_error_response(str(error), 400301))


@router.get("/{job_id}")
def get_job(job_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).job_detail(job_id))
    except RoleEvolutionServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))


@router.patch("/{job_id}")
def update_job(job_id: str, payload: dict, session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).job_detail(job_id), message="Job update is read-only in demo mode")
    except RoleEvolutionServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))


@router.get("/{job_id}/skills")
def get_job_skills(job_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).job_detail(job_id)["skills"])
    except RoleEvolutionServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))


@router.get("/{job_id}/evidences")
def get_job_evidences(job_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        RoleEvolutionService(session).job_detail(job_id)
        return api_response(RoleEvolutionService(session).evidences(job_id))
    except RoleEvolutionServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))


@router.get("/{job_id}/versions")
def get_job_versions(job_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).versions(job_id))
    except RoleEvolutionServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))


@router.get("/{job_id}/versions/{version_id}")
def get_job_version(job_id: str, version_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).version(job_id, version_id))
    except RoleEvolutionServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))


@router.post("/{job_id}/publish")
def publish_job(job_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).job_detail(job_id), message="Job publish queued for review")
    except RoleEvolutionServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
