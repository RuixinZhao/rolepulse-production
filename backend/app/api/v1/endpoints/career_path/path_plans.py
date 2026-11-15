from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_candidate_user
from app.api.v1.placeholders import api_error_response, api_response
from app.db.session import get_db
from app.domain.auth.models import AuthUser
from app.schemas.career_path.path_plan import (
    CreatePathPlanRequest,
    LearningGuideRequest,
    RecalculatePathPlanRequest,
    SimulateSkillRequest,
)
from app.services.career_path.path_service import CareerPathService, PathServiceError
from app.services.matching_diagnosis.matching_service import MatchServiceError

router = APIRouter()


def _error(error: PathServiceError) -> JSONResponse:
    return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))


@router.post("", status_code=201)
async def create_path_plan(
    payload: CreatePathPlanRequest,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        plan = CareerPathService(session, current_user.id).create(payload.model_dump(mode="json"))
    except (PathServiceError, MatchServiceError) as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(plan.payload, message="Career path created")


@router.get("/active")
async def get_active_path_plan(
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        plan = CareerPathService(session, current_user.id).active()
    except PathServiceError as error:
        return _error(error)
    return api_response(plan.payload["steps"])


@router.get("/active/adjacent-jobs")
async def get_active_adjacent_jobs(
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        plan = CareerPathService(session, current_user.id).active()
    except PathServiceError as error:
        return _error(error)
    return api_response(plan.payload["adjacent_jobs"])


@router.get("/active/simulations")
async def get_active_simulations(
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        plan = CareerPathService(session, current_user.id).active()
    except PathServiceError as error:
        return _error(error)
    return api_response(plan.payload["simulations"])


@router.post("/active/simulate")
async def simulate_active_skill(
    payload: SimulateSkillRequest,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    service = CareerPathService(session, current_user.id)
    try:
        result = service.simulate(service.active(), payload.model_dump())
    except PathServiceError as error:
        return _error(error)
    return api_response(result)


@router.get("/{plan_id}")
async def get_path_plan(
    plan_id: str,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        plan = CareerPathService(session, current_user.id).get(plan_id)
    except PathServiceError as error:
        return _error(error)
    return api_response(plan.payload)


@router.post("/{plan_id}/simulate")
async def simulate_path_plan(
    plan_id: str,
    payload: SimulateSkillRequest,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    service = CareerPathService(session, current_user.id)
    try:
        result = service.simulate(service.get(plan_id), payload.model_dump())
    except PathServiceError as error:
        return _error(error)
    return api_response(result)


@router.post("/{plan_id}/learning-guides")
async def create_learning_guide(
    plan_id: str,
    payload: LearningGuideRequest,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    service = CareerPathService(session, current_user.id)
    try:
        guide = await service.learning_guide(service.get(plan_id), payload.model_dump())
    except PathServiceError as error:
        return _error(error)
    return api_response(guide, message="Learning guide generated")


@router.post("/{plan_id}/recalculate")
async def recalculate_path_plan(
    plan_id: str,
    payload: RecalculatePathPlanRequest | None = None,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    service = CareerPathService(session, current_user.id)
    try:
        plan = service.recalculate(
            service.get(plan_id),
            payload.model_dump(mode="json") if payload else {},
        )
    except (PathServiceError, MatchServiceError) as error:
        return JSONResponse(status_code=error.http_status, content=api_error_response(error.message, error.code))
    return api_response(plan.payload, message="Career path recalculated")


@router.get("/{plan_id}/adjacent-jobs")
async def get_adjacent_jobs(
    plan_id: str,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        plan = CareerPathService(session, current_user.id).get(plan_id)
    except PathServiceError as error:
        return _error(error)
    return api_response(plan.payload["adjacent_jobs"])
