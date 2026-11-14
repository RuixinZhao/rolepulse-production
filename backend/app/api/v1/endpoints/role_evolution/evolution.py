from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.domain.auth.models import AuthUser
from app.services.auth import ROLE_ADMIN
from app.api.v1.placeholders import api_error_response, api_response
from app.db.session import get_db
from app.services.role_evolution.evolution_service import RoleEvolutionService, RoleEvolutionServiceError

router = APIRouter()


def _error(error: RoleEvolutionServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=error.http_status,
        content=api_error_response(error.message, error.code),
    )


@router.get("/quarter-workspace")
def get_quarter_workspace(
    job_id: str, previous_period: str | None = None, current_period: str | None = None,
    skill_id: str = "all", session: Session = Depends(get_db),
) -> Any:
    try:
        service = RoleEvolutionService(session)
        return api_response(service.quarter_workspace(job_id, previous_period, current_period, skill_id))
    except RoleEvolutionServiceError as error:
        return _error(error)


@router.get("/quarter-evidences")
def get_quarter_evidences(
    job_id: str, skill_id: str, previous_period: str | None = None,
    current_period: str | None = None, session: Session = Depends(get_db),
) -> Any:
    try:
        service = RoleEvolutionService(session)
        return api_response(service.quarter_evidences(job_id, previous_period, current_period, skill_id))
    except RoleEvolutionServiceError as error:
        return _error(error)


@router.get("/diff")
def get_diff(
    job_id: str,
    previous_period: str | None = None,
    current_period: str | None = None,
    session: Session = Depends(get_db),
) -> Any:
    try:
        return api_response(RoleEvolutionService(session).diff(job_id, previous_period, current_period))
    except RoleEvolutionServiceError as error:
        return _error(error)


@router.get("/timeline")
def get_timeline(job_id: str, granularity: str = "auto", session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).timeline(job_id, granularity))
    except RoleEvolutionServiceError as error:
        return _error(error)


@router.get("/summary")
def get_temporal_summary(job_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).temporal_summary(job_id))
    except RoleEvolutionServiceError as error:
        return _error(error)


@router.post("/recompute")
def recompute_evolution(
    payload: dict[str, Any],
    session: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
) -> Any:
    try:
        return api_response(
            RoleEvolutionService(session).recompute(str(payload.get("job_id") or "")),
            message="Evolution candidate recomputed",
        )
    except RoleEvolutionServiceError as error:
        return _error(error)


@router.get("/events")
def get_events(job_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).events(job_id))
    except RoleEvolutionServiceError as error:
        return _error(error)


@router.get("/skills/{skill_id}/trend")
def get_skill_trend(skill_id: str, job_id: str, granularity: str = "auto", session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).skill_trend(job_id, skill_id, granularity))
    except RoleEvolutionServiceError as error:
        return _error(error)


@router.get("/events/{event_id}/evidences")
def get_event_evidences(event_id: str, session: Session = Depends(get_db)) -> Any:
    return api_response(RoleEvolutionService(session).evidences(event_id))


@router.get("/events/{event_id}/causes")
def get_event_causes(event_id: str, session: Session = Depends(get_db)) -> Any:
    return api_response(RoleEvolutionService(session).event_causes(event_id))


@router.get("/lineage")
def get_lineage(job_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).lineage(job_id))
    except RoleEvolutionServiceError as error:
        return _error(error)


@router.get("/segment-comparison")
def get_segment_comparison(job_id: str, session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).segment_comparison(job_id))
    except RoleEvolutionServiceError as error:
        return _error(error)


@router.post("/reports")
def create_evolution_report(payload: dict[str, Any], session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(RoleEvolutionService(session).report(payload), message="Evolution report generated")
    except RoleEvolutionServiceError as error:
        return _error(error)


@router.post("/ai-analysis")
async def create_evolution_ai_analysis(payload: dict[str, Any], session: Session = Depends(get_db)) -> Any:
    try:
        return api_response(await RoleEvolutionService(session).ai_analysis(payload), message="Evolution AI analysis generated")
    except RoleEvolutionServiceError as error:
        return _error(error)


@router.get("/review-candidates")
def list_evolution_review_candidates(
    user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> Any:
    from app.services.role_evolution.evolution_review import EvolutionReviewService, serialize_candidate
    return api_response([serialize_candidate(item) for item in EvolutionReviewService(session).list()])


@router.post("/review-candidates/{candidate_id}/decision")
def decide_evolution_review_candidate(
    candidate_id: str, payload: dict[str, Any],
    user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> Any:
    from app.services.role_evolution.evolution_review import EvolutionReviewService, serialize_candidate
    item = EvolutionReviewService(session).decide(candidate_id, str(payload.get("decision") or ""), str(payload.get("note") or ""), user)
    return api_response(serialize_candidate(item))


@router.post("/review-candidates/{candidate_id}/retry")
def retry_evolution_auto_apply(
    candidate_id: str, user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> Any:
    from app.services.role_evolution.evolution_auto_apply import apply_candidate
    from app.services.role_evolution.evolution_review import EvolutionReviewService, serialize_candidate
    from app.domain.role_evolution.models import EvolutionReviewCandidate
    from app.services.auth import AuthError
    item = session.get(EvolutionReviewCandidate, candidate_id)
    if item is None:
        raise AuthError("演化候选不存在", 404302, 404)
    if not item.snapshot.get("eligible_for_automation"):
        raise AuthError("该候选需要人工审核", 409307, 409)
    success, message = apply_candidate(session, candidate_id)
    session.expire_all()
    item = session.get(EvolutionReviewCandidate, candidate_id)
    return api_response({"success": success, "message": message, "candidate": serialize_candidate(item)})
