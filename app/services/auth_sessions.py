"""Session credentials and second factors. Call mutations under the company lock."""

import base64
import hmac
import time
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import compare_digest, token_urlsafe

import pyotp
from cryptography.fernet import Fernet
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import LoginSession, RefreshCredential, Role, User, UserRole


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def digest(secret: str):
    return sha256(secret.encode()).hexdigest()


def new_family(db: Session, user: User, *, verified: bool):
    csrf = token_urlsafe(32)
    family = LoginSession(
        tenant_id=user.tenant_id,
        user_id=user.id,
        csrf_hash=digest(csrf),
        expires_at=now() + timedelta(days=7),
        mfa_verified=verified,
    )
    db.add(family)
    db.flush()
    return family, csrf


def issue_refresh(db, family):
    raw = token_urlsafe(48)
    db.add(RefreshCredential(digest=digest(raw), family_id=family.id))
    return raw


def revoke_sessions(db, tenant_id, user_id=None):
    stmt = update(LoginSession).where(
        LoginSession.tenant_id == tenant_id, LoginSession.revoked.is_(False)
    )
    if user_id is not None:
        stmt = stmt.where(LoginSession.user_id == user_id)
    db.execute(stmt.values(revoked=True))
    # Invalidate pending resets along with the account's existing sessions.
    stmt = update(User).where(
        User.tenant_id == tenant_id, User.reset_digest.is_not(None)
    )
    if user_id is not None:
        stmt = stmt.where(User.id == user_id)
    db.execute(stmt.values(reset_digest=None, reset_expires=None))


def requires_factor(db, tenant, user):
    if user.totp_enabled:
        return True
    return (
        tenant.require_admin_mfa
        and db.scalar(
            select(Role.id)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(
                Role.tenant_id == tenant.id,
                UserRole.tenant_id == tenant.id,
                UserRole.user_id == user.id,
                Role.name == "admin",
            )
        )
        is not None
    )


def cipher():
    settings = get_settings()
    if settings.mfa_encryption_key:
        return Fernet(settings.mfa_encryption_key.get_secret_value().encode())
    # Domain-separated key for local development. Production uses its own Fernet key.
    key = hmac.digest(
        settings.require_jwt_secret().encode(), b"rag/totp-encryption/v1", "sha256"
    )
    return Fernet(base64.urlsafe_b64encode(key))


def verify_factor(user, value):
    if not value or not user.totp_secret:
        return False
    if value.isascii() and value.isdigit() and len(value) == 6:
        otp = pyotp.TOTP(cipher().decrypt(user.totp_secret.encode()).decode())
        current = int(time.time()) // otp.interval
        for counter in (current, current - 1, current + 1):
            if counter > (user.totp_counter or 0) and compare_digest(
                otp.at(counter * otp.interval), value
            ):
                user.totp_counter = counter
                return True
    elif user.totp_enabled:
        remaining = list(user.recovery_hashes or [])
        for hashed in remaining:
            if compare_digest(hashed, digest(value)):
                remaining.remove(hashed)
                user.recovery_hashes = remaining
                return True
    return False
