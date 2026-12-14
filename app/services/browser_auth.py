"""Serialize credentials and session mutations with Phase 1's company lifecycle lock."""

from contextlib import contextmanager
from secrets import compare_digest

from fastapi import HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.tokens import create_access_token
from app.db.models import (
    LoginSession,
    RefreshCredential,
    SSOPolicy,
    Tenant,
    User,
    UserRole,
)
from app.schemas.auth import TokenResponse
from app.services import auth_service
from app.services.auth_limits import account_limit
from app.services.auth_sessions import digest, issue_refresh, now, requires_factor
from app.services.management import company_transaction

REFRESH = "__Host-rag-refresh"
CSRF = "__Host-rag-csrf"


def denied():
    return HTTPException(
        401, "Invalid credentials.", headers={"WWW-Authenticate": "Bearer"}
    )


@contextmanager
def credential_scope(db, data, *, login):
    account_limit("login", data.company_slug, data.email)
    tid = db.scalar(select(Tenant.id).where(Tenant.slug == data.company_slug))
    password = data.password.get_secret_value()
    if not tid:
        auth_service.verify_password(password, auth_service._DUMMY_PASSWORD_HASH)
        raise denied()
    with company_transaction(db, tid, "unauthenticated") as scope:
        try:
            user = auth_service.authenticate_user(
                db, tenant_id=tid, email=data.email, password=password
            )
        except auth_service.AuthenticationError:
            scope.record("login.denied", tid)
        else:
            policy = db.get(SSOPolicy, tid) if login else None
            if policy and not (
                user.id == policy.break_glass_id
                and user.totp_enabled
                and db.scalar(scope.admins().where(User.id == user.id))
            ):
                scope.record("login.denied", user.id)
            else:
                scope.actor = user.id
                yield scope, user
                return
    raise denied()


def session_response(db, response, family, csrf):
    raw = issue_refresh(db, family)
    remaining = max(1, int((family.expires_at - now()).total_seconds()))
    for name, value, http_only in ((REFRESH, raw, True), (CSRF, csrf, False)):
        response.set_cookie(
            name,
            value,
            secure=True,
            httponly=http_only,
            samesite="strict",
            path="/",
            max_age=remaining,
        )
    memberships = db.scalars(
        select(UserRole.role_id).where(
            UserRole.tenant_id == family.tenant_id, UserRole.user_id == family.user_id
        )
    )
    return TokenResponse(
        access_token=create_access_token(
            user_id=family.user_id,
            tenant_id=family.tenant_id,
            session_id=family.id,
            role_ids=tuple(memberships),
        ),
        expires_in=get_settings().jwt_access_token_expire_minutes * 60,
    )


def cookie_operation(
    db: Session, request: Request, response: Response, *, logout: bool
):
    raw = request.cookies.get(REFRESH, "")
    if not raw or len(raw) > 128:
        raise denied()
    hashed = digest(raw)
    tid = db.scalar(
        select(LoginSession.tenant_id)
        .join(RefreshCredential)
        .where(RefreshCredential.digest == hashed)
    )
    if not tid:
        raise denied()
    with company_transaction(db, tid, "unauthenticated") as scope:
        ticket = db.get(RefreshCredential, hashed)
        if ticket is None:
            raise denied()
        family = db.get(LoginSession, ticket.family_id)
        if family is None or family.tenant_id != scope.tenant.id:
            raise denied()
        scope.actor = family.user_id
        csrf = request.cookies.get(CSRF, "")
        supplied = request.headers.get("X-CSRF-Token", "")
        if (
            not csrf
            or not compare_digest(digest(csrf), digest(supplied))
            or not compare_digest(family.csrf_hash, digest(csrf))
        ):
            scope.record("session.csrf_denied", family.id)
            error = HTTPException(403, "Invalid CSRF proof.")
        elif ticket.used:
            family.revoked = True
            scope.record("session.refresh_reuse", family.id)
            error = denied()
        else:
            user = scope.user(family.user_id)
            if (
                family.revoked
                or family.expires_at <= now()
                or not scope.tenant.is_active
                or not user.is_active
                or (requires_factor(db, scope.tenant, user) and not family.mfa_verified)
            ):
                raise denied()
            ticket.used = True
            if logout:
                family.revoked = True
                scope.record("session.logout", family.id)
                for name in (REFRESH, CSRF):
                    response.delete_cookie(
                        name,
                        path="/",
                        secure=True,
                        httponly=name == REFRESH,
                        samesite="strict",
                    )
                return
            scope.record("session.refresh", family.id)
            return session_response(db, response, family, csrf)
    raise error


@contextmanager
def bearer_scope(db, principal):
    uid, tid, sid = principal.user.id, principal.tenant_id, principal.session_id
    with company_transaction(db, tid, uid) as scope:
        user = scope.user(uid)
        family = db.get(LoginSession, sid)
        if not (
            scope.tenant.is_active
            and user.is_active
            and family
            and family.user_id == uid
            and family.tenant_id == tid
            and not family.revoked
            and family.expires_at > now()
        ):
            raise denied()
        yield scope, user
