from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_candidate_user
from app.api.v1.placeholders import api_error_response, api_response
from app.db.session import get_db
from app.domain.auth.models import AuthUser
from app.domain.matching_diagnosis.models import Job, JobVersion
from app.schemas.matching_diagnosis.matching import CreateMatchRequest, RankMatchesRequest
from app.services.matching_diagnosis.matching_service import MatchingService, MatchServiceError
from app.services.role_evolution.evolution_service import RoleEvolutionService, RoleEvolutionServiceError

router = APIRouter()


def _matching_stage(job: Job) -> str:
    if job.source_type.endswith("_candidate"):
        return "emerging"
    if job.source_type in {"demo_curated", "synthetic_benchmark"}:
        return "mature"
    return "growing"


@router.get("/jobs")
async def list_matching_jobs(session: Session = Depends(get_db)) -> Any:
    """Return the operational catalogue used by the match engine.

    This deliberately does not call the role-evolution ``/jobs`` route.  That
    route projects the governance schema and may be unavailable while its JD
    assignment workflow is being maintained; it must not hide otherwise
    matchable ``talent_jobs`` from candidates.
    """
    jobs = list(session.scalars(select(Job).where(Job.active).order_by(Job.name)))
    versions = list(session.scalars(
        select(JobVersion).where(JobVersion.job_id.in_([job.id for job in jobs]))
        .order_by(JobVersion.published_at.desc())
    )) if jobs else []
    latest_versions: dict[str, JobVersion] = {}
    for version in versions:
        latest_versions.setdefault(version.job_id, version)

    matchable_jobs = [job for job in jobs if job.id in latest_versions]
    return api_response([
        {
            "id": job.id,
            "name": job.name,
            "status": "active",
            "stage": _matching_stage(job),
            "confidence": 0.9 if job.source_type in {"demo_curated", "synthetic_benchmark"} else 0.75,
            "current_version": latest_versions[job.id].id,
            "company_count": 1 if job.source_type == "synthetic_benchmark" else 0,
            "jd_count": 1 if job.source_type == "synthetic_benchmark" else 0,
            "updated_at": (
                latest_versions[job.id].published_at.isoformat()
            ),
            "audit_status": "candidate" if job.source_type.endswith("_candidate") else "approved",
        }
        for job in matchable_jobs
    ])


@router.post("/version-comparison")
async def create_version_comparison(
    payload: dict[str, Any],
    session: Session = Depends(get_db),
) -> Any:
    try:
        return api_response(RoleEvolutionService(session).version_comparison(payload))
    except RoleEvolutionServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))


@router.post("")
async def create_match(
    payload: CreateMatchRequest,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        result = MatchingService(session, current_user.id).create(payload.model_dump())
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(result.payload, message="Match completed")


@router.post("/rankings")
async def rank_matches(
    payload: RankMatchesRequest,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        result = MatchingService(session, current_user.id).rank(
            payload.model_dump(),
            payload.limit,
        )
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(result, message="Match ranking completed")


@router.get("/{match_id}")
async def get_match(
    match_id: str,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        result = MatchingService(session, current_user.id).get(match_id)
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(result.payload)


@router.get("/{match_id}/explanation")
async def get_match_explanation(
    match_id: str,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    service = MatchingService(session, current_user.id)
    try:
        result = service.get(match_id)
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(service.explanation(result))


@router.get("/{match_id}/graph-overlay")
async def get_match_graph_overlay(
    match_id: str,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        result = MatchingService(session, current_user.id).get(match_id)
    except MatchServiceError as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(result.payload["graph_overlay"])
