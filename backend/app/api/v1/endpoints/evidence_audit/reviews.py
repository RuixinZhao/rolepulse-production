from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.api.v1.placeholders import api_response
from app.db.session import get_db
from app.domain.auth.models import AuthUser
from app.domain.emerging_role_radar.models import RoleApplication
from app.services.auth import ROLE_ADMIN
from app.services.emerging_role_radar.role_application_service import (
    RoleApplicationService,
)


router = APIRouter()


def _review_status(status: str) -> str:
    return {
        "submitted": "pending",
        "needs_evidence": "deferred",
        "approved": "approved",
        "rejected": "rejected",
    }.get(status, "pending")


def _application_id(review_id: str) -> str:
    return review_id.removeprefix("review_")


def _review_note(payload: dict[str, Any] | None) -> str | None:
    if not payload:
        return None
    value = payload.get("review_note", payload.get("note"))
    return str(value) if value is not None else None


def _serialize_review(item: RoleApplication) -> dict[str, Any]:
    return {
        "id": f"review_{item.id}",
        "title": f"{item.role_name} 新增岗位申请",
        "status": _review_status(item.status),
        "priority": "高" if item.evidence_count >= 8 else "中",
        "evidence": item.evidence_count,
        "type": "new_role_application",
        "source": item.applicant_company,
        "submitted_by": item.applicant_name,
        "submitted_at": item.submitted_at.isoformat(),
        "reviewer": item.reviewer_name,
        "review_note": item.review_note,
        "graph_id": item.graph_id,
    }


def _apply_review_action(
    review_id: str,
    status: str,
    payload: dict[str, Any] | None,
    user: AuthUser,
    session: Session,
) -> dict[str, Any]:
    item = RoleApplicationService(session).review(
        _application_id(review_id),
        status,
        user,
        _review_note(payload),
    )
    return api_response(_serialize_review(item), message="审核状态已更新")


@router.get("")
def list_reviews(
    user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    applications = RoleApplicationService(session).list_for_user(user)
    items = [_serialize_review(item) for item in applications]
    return api_response(items)


@router.get("/{review_id}")
def get_review(
    review_id: str,
    user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    item = RoleApplicationService(session).get_for_user(_application_id(review_id), user)
    return api_response(_serialize_review(item))


@router.patch("/{review_id}")
def update_review(
    review_id: str,
    payload: dict[str, Any],
    user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    current = RoleApplicationService(session).get_for_user(_application_id(review_id), user)
    status = str(payload.get("status", current.status))
    mapped_status = "needs_evidence" if status in {"deferred", "needs_evidence"} else status
    return _apply_review_action(review_id, mapped_status, payload, user, session)


@router.post("/{review_id}/approve")
def approve_review(
    review_id: str,
    payload: dict[str, Any] | None = None,
    user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    return _apply_review_action(review_id, "approved", payload, user, session)


@router.post("/{review_id}/reject")
def reject_review(
    review_id: str,
    payload: dict[str, Any] | None = None,
    user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    return _apply_review_action(review_id, "rejected", payload, user, session)


@router.post("/{review_id}/request-evidence")
def request_review_evidence(
    review_id: str,
    payload: dict[str, Any] | None = None,
    user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    return _apply_review_action(review_id, "needs_evidence", payload, user, session)


@router.post("/{review_id}/defer")
def defer_review(
    review_id: str,
    payload: dict[str, Any] | None = None,
    user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    return _apply_review_action(review_id, "needs_evidence", payload, user, session)
