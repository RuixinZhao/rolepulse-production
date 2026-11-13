"""Apply configured passwords to the three seeded accounts after restoring a DB.

Run once using: compose run --rm -T --no-deps backend python < this_file
Does not print credentials or change other users. Invalidates seeded-account sessions.
"""
from sqlalchemy import update
from app.core.config import settings
from app.db.session import SessionLocal
from app.domain.auth.models import AuthSession
from app.services.auth import AuthService, normalize_account, password_hasher, _utc_now, _validate_password

with SessionLocal() as session:
    service = AuthService(session)
    for role in ('candidate', 'hr', 'admin'):
        account = getattr(settings, f'auth_{role}_account')
        password = getattr(settings, f'auth_{role}_password')
        _validate_password(password)
        user = service._find_user(*normalize_account(account))
        if user is None:
            raise RuntimeError(f'{role} account missing; start backend once first')
        user.password_hash = password_hasher.hash(password)
        user.password_changed_at = _utc_now()
        user.failed_login_count = 0
        user.locked_until = None
        session.execute(update(AuthSession).where(AuthSession.user_id == user.id).values(revoked_at=_utc_now()))
    session.commit()
print('Configured seeded account passwords applied; old sessions invalidated')
