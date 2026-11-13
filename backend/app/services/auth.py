import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
try:  # argon2-cffi renamed this exception across releases
    from argon2.exceptions import InvalidHashError
except ImportError:  # pragma: no cover - compatibility for older runtimes
    from argon2.exceptions import VerificationError as InvalidHashError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.domain.auth.models import AuthSession, AuthUser, LoginAudit
from app.schemas.auth import LoginRequest, RegisterRequest


ROLE_USER = "ROLE_USER"
ROLE_HR = "ROLE_HR"
ROLE_EXPERT = "ROLE_EXPERT"
ROLE_ADMIN = "ROLE_ADMIN"
ORGANIZATION_ROLES = {ROLE_HR, ROLE_ADMIN}

password_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=2)


class AuthError(Exception):
    def __init__(self, message: str, code: int, http_status: int) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def normalize_account(account: str) -> tuple[str, str]:
    value = account.strip().lower()
    if re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        return "email", value
    phone = re.sub(r"[\s-]", "", account.strip())
    if re.fullmatch(r"\+?\d{7,20}", phone):
        return "phone", phone
    raise AuthError("请输入有效的邮箱或手机号", 400201, 400)


def _lookup_hash(value: str) -> str:
    return hmac.new(
        settings.auth_lookup_secret.encode("utf-8"),
        value.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _mask_account(account_type: str, value: str) -> str:
    if account_type == "email":
        name, domain = value.split("@", 1)
        shown = name[:2] if len(name) > 2 else name[:1]
        return f"{shown}{'*' * max(2, len(name) - len(shown))}@{domain}"
    return f"{value[:3]}****{value[-4:]}" if len(value) > 7 else f"{value[:2]}***"


def _validate_password(password: str) -> None:
    checks = [
        len(password) >= 8,
        any(char.islower() for char in password),
        any(char.isupper() for char in password),
        any(char.isdigit() for char in password),
    ]
    if not all(checks):
        raise AuthError("密码至少 8 位，并包含大写字母、小写字母和数字", 400202, 400)


def serialize_user(user: AuthUser) -> dict[str, object]:
    account_type = "email" if user.email_hash else "phone"
    account = user.email_masked if account_type == "email" else user.phone_masked
    return {
        "id": user.id,
        "display_name": user.display_name,
        "account": account or "",
        "account_type": account_type,
        "role": user.role,
        "enterprise_id": user.enterprise_id,
        "must_change_password": user.must_change_password,
    }


def serialize_session(item: AuthSession, current_token_hash: str) -> dict[str, object]:
    user_agent = item.user_agent or "未知设备"
    device = user_agent[:80]
    return {
        "id": item.id,
        "current": hmac.compare_digest(item.token_hash, current_token_hash),
        "remember_me": item.remember_me,
        "client_ip": item.client_ip,
        "device": device,
        "created_at": item.created_at,
        "last_active_at": item.last_active_at,
        "expires_at": item.expires_at,
    }


class AuthService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def _find_user(self, account_type: str, normalized: str) -> AuthUser | None:
        lookup = _lookup_hash(normalized)
        field = AuthUser.email_hash if account_type == "email" else AuthUser.phone_hash
        return self.session.scalar(select(AuthUser).where(field == lookup))

    def _audit(
        self,
        event: str,
        success: bool,
        account_hash: str | None,
        user_id: str | None,
        client_ip: str | None,
        user_agent: str | None,
        reason: str | None = None,
    ) -> None:
        self.session.add(LoginAudit(
            id=str(uuid4()),
            event=event,
            success=success,
            account_hash=account_hash,
            user_id=user_id,
            client_ip=client_ip,
            user_agent=(user_agent or "")[:512] or None,
            reason=reason,
        ))

    def register(
        self,
        payload: RegisterRequest,
        client_ip: str | None,
        user_agent: str | None,
    ) -> AuthUser:
        if not payload.consent:
            raise AuthError("请先同意用户协议和隐私政策", 400203, 400)
        account_type, normalized = normalize_account(payload.account)
        if self._find_user(account_type, normalized):
            raise AuthError("该账号已注册，请直接登录", 409201, 409)
        _validate_password(payload.password)
        lookup = _lookup_hash(normalized)
        masked = _mask_account(account_type, normalized)
        user = AuthUser(
            id=str(uuid4()),
            email_hash=lookup if account_type == "email" else None,
            phone_hash=lookup if account_type == "phone" else None,
            email_masked=masked if account_type == "email" else None,
            phone_masked=masked if account_type == "phone" else None,
            display_name=payload.display_name.strip(),
            password_hash=password_hasher.hash(payload.password),
            role=ROLE_USER,
            status="active",
        )
        self.session.add(user)
        self._audit("register", True, lookup, user.id, client_ip, user_agent)
        self.session.commit()
        self.session.refresh(user)
        return user

    def create_system_user(
        self,
        account: str,
        password: str,
        display_name: str,
        role: str,
        enterprise_id: str | None = None,
    ) -> AuthUser | None:
        if not account or not password:
            return None
        account_type, normalized = normalize_account(account)
        existing = self._find_user(account_type, normalized)
        if existing:
            try:
                password_hasher.verify(existing.password_hash, password)
            except (VerifyMismatchError, InvalidHashError):
                existing.password_hash = password_hasher.hash(password)
                existing.password_changed_at = _utc_now()
            existing.display_name = display_name
            existing.role = role
            existing.enterprise_id = enterprise_id
            existing.status = "active"
            existing.failed_login_count = 0
            existing.locked_until = None
            existing.must_change_password = False
            self.session.commit()
            self.session.refresh(existing)
            return existing
        _validate_password(password)
        lookup = _lookup_hash(normalized)
        masked = _mask_account(account_type, normalized)
        user = AuthUser(
            id=str(uuid4()),
            email_hash=lookup if account_type == "email" else None,
            phone_hash=lookup if account_type == "phone" else None,
            email_masked=masked if account_type == "email" else None,
            phone_masked=masked if account_type == "phone" else None,
            display_name=display_name,
            password_hash=password_hasher.hash(password),
            role=role,
            enterprise_id=enterprise_id,
            status="active",
            must_change_password=False,
        )
        self.session.add(user)
        self.session.commit()
        return user

    def ensure_unique_admin(
        self,
        account: str,
        password: str,
    ) -> AuthUser | None:
        if not account or not password:
            return None
        account_type, normalized = normalize_account(account)
        _validate_password(password)
        lookup = _lookup_hash(normalized)
        field = AuthUser.email_hash if account_type == "email" else AuthUser.phone_hash
        admin = self.session.scalar(select(AuthUser).where(field == lookup))
        if admin is None:
            admin = self.create_system_user(
                account,
                password,
                "专家管理员",
                ROLE_ADMIN,
            )
            if admin is None:
                return None

        try:
            password_hasher.verify(admin.password_hash, password)
        except (VerifyMismatchError, InvalidHashError):
            admin.password_hash = password_hasher.hash(password)
            admin.password_changed_at = _utc_now()

        admin.display_name = "专家管理员"
        admin.role = ROLE_ADMIN
        admin.enterprise_id = None
        admin.status = "active"
        admin.failed_login_count = 0
        admin.locked_until = None

        duplicate_ids = self.session.scalars(
            select(AuthUser.id).where(
                AuthUser.id != admin.id,
                AuthUser.role.in_((ROLE_EXPERT, ROLE_ADMIN)),
            )
        ).all()
        if duplicate_ids:
            self.session.execute(
                update(AuthUser)
                .where(AuthUser.id.in_(duplicate_ids))
                .values(status="disabled")
            )
            self.session.execute(
                update(AuthSession)
                .where(
                    AuthSession.user_id.in_(duplicate_ids),
                    AuthSession.revoked_at.is_(None),
                )
                .values(revoked_at=_utc_now())
            )
        self.session.commit()
        self.session.refresh(admin)
        return admin

    def login(
        self,
        payload: LoginRequest,
        client_ip: str | None,
        user_agent: str | None,
    ) -> tuple[AuthUser, AuthSession, str]:
        account_type, normalized = normalize_account(payload.account)
        lookup = _lookup_hash(normalized)
        user = self._find_user(account_type, normalized)
        if user is None:
            self._audit("login", False, lookup, None, client_ip, user_agent, "invalid_credentials")
            self.session.commit()
            raise AuthError("账号或密码错误", 401201, 401)

        now = _utc_now()
        locked_until = _as_utc(user.locked_until)
        if locked_until and locked_until > now:
            raise AuthError("账号已临时锁定，请稍后再试", 423201, 423)
        if user.status != "active":
            raise AuthError("账号当前不可用，请联系管理员", 403201, 403)

        login_type_valid = (
            payload.login_type == "personal" and user.role == ROLE_USER
        ) or (
            payload.login_type == "organization" and user.role in ORGANIZATION_ROLES
        )
        if not login_type_valid:
            self._audit("login", False, lookup, user.id, client_ip, user_agent, "login_type_mismatch")
            self.session.commit()
            raise AuthError("该账号不属于当前登录入口", 403202, 403)

        try:
            password_hasher.verify(user.password_hash, payload.password)
        except (VerifyMismatchError, InvalidHashError):
            user.failed_login_count += 1
            if user.failed_login_count >= settings.auth_max_failed_logins:
                user.locked_until = now + timedelta(minutes=settings.auth_lock_minutes)
                user.failed_login_count = 0
            self._audit("login", False, lookup, user.id, client_ip, user_agent, "invalid_credentials")
            self.session.commit()
            raise AuthError("账号或密码错误", 401201, 401)

        if password_hasher.check_needs_rehash(user.password_hash):
            user.password_hash = password_hasher.hash(payload.password)
        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now
        raw_token = secrets.token_urlsafe(48)
        token_hash = _lookup_hash(raw_token)
        lifetime = (
            timedelta(days=settings.auth_remember_days)
            if payload.remember_me
            else timedelta(hours=settings.auth_session_hours)
        )
        auth_session = AuthSession(
            id=str(uuid4()),
            token_hash=token_hash,
            user_id=user.id,
            remember_me=payload.remember_me,
            client_ip=client_ip,
            user_agent=(user_agent or "")[:512] or None,
            expires_at=now + lifetime,
        )
        self.session.add(auth_session)
        self._audit("login", True, lookup, user.id, client_ip, user_agent)
        self.session.commit()
        self.session.refresh(auth_session)
        return user, auth_session, raw_token

    def current(self, raw_token: str | None) -> tuple[AuthUser, AuthSession, str]:
        if not raw_token:
            raise AuthError("登录状态已失效，请重新登录", 401202, 401)
        token_hash = _lookup_hash(raw_token)
        auth_session = self.session.scalar(
            select(AuthSession).where(AuthSession.token_hash == token_hash)
        )
        now = _utc_now()
        if (
            auth_session is None
            or auth_session.revoked_at is not None
            or (_as_utc(auth_session.expires_at) or now) <= now
        ):
            raise AuthError("登录状态已失效，请重新登录", 401202, 401)
        user = self.session.get(AuthUser, auth_session.user_id)
        if user is None or user.status != "active":
            raise AuthError("账号当前不可用", 403201, 403)
        auth_session.last_active_at = now
        self.session.commit()
        return user, auth_session, token_hash

    def logout(
        self,
        raw_token: str | None,
        client_ip: str | None,
        user_agent: str | None,
    ) -> None:
        if not raw_token:
            return
        token_hash = _lookup_hash(raw_token)
        auth_session = self.session.scalar(
            select(AuthSession).where(AuthSession.token_hash == token_hash)
        )
        if auth_session and auth_session.revoked_at is None:
            auth_session.revoked_at = _utc_now()
            self._audit("logout", True, None, auth_session.user_id, client_ip, user_agent)
            self.session.commit()

    def list_sessions(self, user_id: str, current_token_hash: str) -> list[dict[str, object]]:
        now = _utc_now()
        items = self.session.scalars(
            select(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > now,
            )
            .order_by(AuthSession.created_at.desc())
        ).all()
        return [serialize_session(item, current_token_hash) for item in items]

    def revoke_session(self, user_id: str, session_id: str) -> None:
        auth_session = self.session.scalar(
            select(AuthSession).where(
                AuthSession.id == session_id,
                AuthSession.user_id == user_id,
            )
        )
        if auth_session is None:
            raise AuthError("会话不存在", 404201, 404)
        auth_session.revoked_at = _utc_now()
        self.session.commit()


def seed_auth_users(session: Session) -> None:
    service = AuthService(session)
    service.create_system_user(
        settings.auth_candidate_account,
        settings.auth_candidate_password,
        "个人求职者",
        ROLE_USER,
    )
    service.create_system_user(
        settings.auth_hr_account,
        settings.auth_hr_password,
        "企业 HR",
        ROLE_HR,
        enterprise_id="enterprise_demo",
    )
    service.ensure_unique_admin(
        settings.auth_admin_account,
        settings.auth_admin_password,
    )
