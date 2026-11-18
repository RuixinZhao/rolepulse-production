"""Role-scoped reads and expert publication of official skill requirements."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.api.v1.endpoints.panorama_graph import graph as graph_api
from app.db.session import get_db
from app.domain.auth.models import AuthUser
from app.schemas.data_governance.knowledge_graph import RoleId, SkillId
from app.services.data_governance.job_catalog_publisher import JobCatalogPublishError
from app.services.data_governance.skill_weights import (
    WeightConflict, WeightPublication, current_weights, publish_weights, published_role_summaries, skill_history, weight_snapshot,
)


router = APIRouter()


@router.get("/roles")
def roles(user: AuthUser = Depends(get_current_user)) -> dict:
    return {"items": published_role_summaries(graph_api._repository())}


@router.get("/roles/{role_id}")
def role(role_id: RoleId, user: AuthUser = Depends(get_current_user)) -> dict:
    try:
        result = current_weights(graph_api._repository(), role_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    if user.role != graph_api.ROLE_ADMIN:
        result["has_pending_draft"] = False
    return result


@router.get("/roles/{role_id}/skills/{skill_id}/history")
def history(role_id: RoleId, skill_id: SkillId, user: AuthUser = Depends(get_current_user)) -> dict:
    try:
        return skill_history(graph_api._repository(), role_id, skill_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/roles/{role_id}/publish")
def publish(role_id: RoleId, body: WeightPublication, user: AuthUser = Depends(get_current_user),
            session: Session = Depends(get_db)) -> dict:
    graph_api.require_graph_admin_role(user)
    try:
        graph = publish_weights(graph_api._repository(), session, role_id, body, actor=str(user.id))
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (WeightConflict, JobCatalogPublishError, FileExistsError) as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    warnings: list[str] = []
    try:
        graph_api._refresh_graph_projections(graph, warnings)
    except Exception:
        warnings.append("权重已发布，图谱索引待刷新。")
    return {**weight_snapshot(graph), "warnings": warnings}
