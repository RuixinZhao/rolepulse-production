from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.v1.placeholders import api_error_response, api_response
from app.core.config import settings
from app.db.session import get_db
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services.auth import AuthError, AuthService, serialize_user


router = APIRouter()


def _client_context(request: Request) -> tuple[str | None, str | None]:
    ip = request.client.host if request.client else None
    return ip, request.headers.get("user-agent")


def _error(error: AuthError) -> JSONResponse:
    return JSONResponse(
        status_code=error.http_status,
        content=api_error_response(error.message, error.code),
    )


def auth_error_handler(_: Request, error: AuthError) -> JSONResponse:
    return _error(error)


def _set_session_cookie(response: Response, raw_token: str, remember_me: bool) -> None:
    max_age = settings.auth_remember_days * 24 * 60 * 60 if remember_me else None
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=raw_token,
        max_age=max_age,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        path="/",
    )


@router.post("/register", status_code=201)
def register(
    payload: RegisterRequest,
    request: Request,
    session: Session = Depends(get_db),
) -> Any:
    ip, user_agent = _client_context(request)
    service = AuthService(session)
    try:
        user = service.register(payload, ip, user_agent)
        login_payload = LoginRequest(
            account=payload.account,
            password=payload.password,
            login_type="personal",
            remember_me=False,
        )
        user, auth_session, raw_token = service.login(login_payload, ip, user_agent)
    except AuthError as error:
        return _error(error)
    response = JSONResponse(
        status_code=201,
        content=api_response({
            "user": serialize_user(user),
            "session": {"id": auth_session.id, "expires_at": auth_session.expires_at.isoformat()},
        }, message="注册成功"),
    )
    _set_session_cookie(response, raw_token, False)
    return response


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    session: Session = Depends(get_db),
) -> Any:
    ip, user_agent = _client_context(request)
    try:
        user, auth_session, raw_token = AuthService(session).login(
            payload, ip, user_agent
        )
    except AuthError as error:
        return _error(error)
    response = JSONResponse(content=api_response({
        "user": serialize_user(user),
        "session": {"id": auth_session.id, "expires_at": auth_session.expires_at.isoformat()},
    }, message="登录成功"))
    _set_session_cookie(response, raw_token, payload.remember_me)
    return response


@router.post("/logout")
def logout(
    request: Request,
    session: Session = Depends(get_db),
) -> Any:
    ip, user_agent = _client_context(request)
    AuthService(session).logout(
        request.cookies.get(settings.auth_cookie_name), ip, user_agent
    )
    response = JSONResponse(content=api_response({"logged_out": True}, message="已退出登录"))
    response.delete_cookie(settings.auth_cookie_name, path="/")
    return response


@router.get("/me")
def me(request: Request, session: Session = Depends(get_db)) -> Any:
    try:
        user, _, _ = AuthService(session).current(
            request.cookies.get(settings.auth_cookie_name)
        )
    except AuthError as error:
        return _error(error)
    return api_response(serialize_user(user))


@router.get("/sessions")
def sessions(request: Request, session: Session = Depends(get_db)) -> Any:
    service = AuthService(session)
    try:
        user, _, token_hash = service.current(
            request.cookies.get(settings.auth_cookie_name)
        )
    except AuthError as error:
        return _error(error)
    return api_response(service.list_sessions(user.id, token_hash))


@router.delete("/sessions/{session_id}")
def revoke_session(
    session_id: str,
    request: Request,
    session: Session = Depends(get_db),
) -> Any:
    service = AuthService(session)
    try:
        user, _, _ = service.current(request.cookies.get(settings.auth_cookie_name))
        service.revoke_session(user.id, session_id)
    except AuthError as error:
        return _error(error)
    return api_response({"session_id": session_id, "revoked": True})
