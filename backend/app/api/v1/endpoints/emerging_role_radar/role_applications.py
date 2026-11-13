from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_roles
from app.api.v1.placeholders import api_response
from app.db.session import get_db
from app.domain.auth.models import AuthUser
from app.schemas.emerging_role_radar.role_application import (
    RoleApplicationCreate,
    RoleApplicationReview,
)
from app.services.auth import ROLE_ADMIN, ROLE_EXPERT, ROLE_HR
from app.services.emerging_role_radar.role_application_service import (
    RoleApplicationService,
    serialize_role_application,
)


router = APIRouter()


@router.get("")
def list_role_applications(
    user: AuthUser = Depends(require_roles(ROLE_HR, ROLE_EXPERT, ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    items = RoleApplicationService(session).list_for_user(user)
    return api_response([serialize_role_application(item) for item in items])


@router.post("", status_code=201)
def create_role_application(
    payload: RoleApplicationCreate,
    user: AuthUser = Depends(require_roles(ROLE_HR)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    item = RoleApplicationService(session).create(payload, user)
    return api_response(serialize_role_application(item), message="岗位申请已提交")


@router.get("/{application_id}")
def get_role_application(
    application_id: str,
    user: AuthUser = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    item = RoleApplicationService(session).get_for_user(application_id, user)
    return api_response(serialize_role_application(item))


@router.get("/{application_id}/history")
def get_role_application_history(
    application_id: str, user: AuthUser = Depends(get_current_user), session: Session = Depends(get_db),
) -> dict[str, Any]:
    return api_response(RoleApplicationService(session).history(application_id, user))


@router.put("/{application_id}")
def update_role_application(
    application_id: str,
    payload: RoleApplicationCreate,
    user: AuthUser = Depends(require_roles(ROLE_HR)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    item = RoleApplicationService(session).update_and_resubmit(application_id, payload, user)
    return api_response(serialize_role_application(item), message="岗位申请已重新提交")


@router.delete("/{application_id}")
def delete_role_application(
    application_id: str,
    user: AuthUser = Depends(require_roles(ROLE_HR)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    RoleApplicationService(session).delete_for_user(application_id, user)
    return api_response({"id": application_id, "deleted": True}, message="岗位申请已撤回，操作记录已保留")


def _review_application(
    application_id: str,
    status: str,
    payload: RoleApplicationReview | None,
    user: AuthUser,
    session: Session,
) -> dict[str, Any]:
    item = RoleApplicationService(session).review(
        application_id,
        status,
        user,
        payload.review_note if payload else None,
    )
    return api_response(serialize_role_application(item), message="审核状态已更新")


@router.post("/{application_id}/submit")
def submit_role_application(
    application_id: str,
    payload: RoleApplicationReview | None = None,
    user: AuthUser = Depends(require_roles(ROLE_HR)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    item = RoleApplicationService(session).resubmit(application_id, user, payload.review_note if payload else None)
    return api_response(serialize_role_application(item), message="岗位申请已重新提交")


@router.post("/{application_id}/request-evidence")
def request_role_application_evidence(
    application_id: str,
    payload: RoleApplicationReview | None = None,
    user: AuthUser = Depends(require_roles(ROLE_EXPERT, ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    return _review_application(application_id, "needs_evidence", payload, user, session)


@router.post("/{application_id}/approve")
def approve_role_application(
    application_id: str,
    payload: RoleApplicationReview | None = None,
    user: AuthUser = Depends(require_roles(ROLE_EXPERT, ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    return _review_application(application_id, "approved", payload, user, session)


@router.post("/{application_id}/reject")
def reject_role_application(
    application_id: str,
    payload: RoleApplicationReview | None = None,
    user: AuthUser = Depends(require_roles(ROLE_EXPERT, ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    return _review_application(application_id, "rejected", payload, user, session)
