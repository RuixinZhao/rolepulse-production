from collections.abc import Callable

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.domain.auth.models import AuthUser
from app.services.auth import AuthError, AuthService, ROLE_USER


def get_current_user(
    request: Request,
    session: Session = Depends(get_db),
) -> AuthUser:
    user, _, _ = AuthService(session).current(
        request.cookies.get(settings.auth_cookie_name)
    )
    return user


def require_roles(*allowed_roles: str) -> Callable[..., AuthUser]:
    def dependency(user: AuthUser = Depends(get_current_user)) -> AuthUser:
        if user.role not in allowed_roles:
            raise AuthError("当前账号没有访问该功能的权限", 403203, 403)
        return user

    return dependency


get_candidate_user = require_roles(ROLE_USER)
