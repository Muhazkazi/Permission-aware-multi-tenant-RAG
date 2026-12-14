"""Browser-bound OIDC sign-in. The callback never sends an app token in a URL."""

import json
from secrets import token_urlsafe
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import Field, SecretStr
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.passwords import hash_password
from app.db.models import Invitation, SSOIdentity, SSOProvider, Tenant, User
from app.db.session import get_db_session
from app.schemas.auth import TokenResponse
from app.schemas.browser import CompanySlug, Input
from app.services import auth_limits, oidc
from app.services.auth_sessions import (
    digest,
    new_family,
    now,
    requires_factor,
    verify_factor,
)
from app.services.browser_auth import denied, session_response
from app.services.management import company_transaction
from app.services.sso import emergency

router = APIRouter(prefix="/auth/sso", tags=["authentication"])
DB = Annotated[Session, Depends(get_db_session)]
STATE = "__Host-rag-oidc"
TICKET = "__Host-rag-finish"
TTL = 300


class SSOStart(Input):
    company_slug: CompanySlug
    provider: Literal["google", "microsoft"]
    invitation: SecretStr | None = Field(None, min_length=1, max_length=128)


class Authorization(Input):
    url: str


class SSOFinish(Input):
    code: SecretStr | None = Field(None, min_length=1, max_length=128)


def remember(response, purpose, data, state=""):
    cookie = digest(data["tenant"]) + "." + token_urlsafe(32)
    key = purpose + ":" + cookie[:64] + ":" + digest(cookie + "." + state)
    payload = oidc.cipher().encrypt(json.dumps([key, data]).encode())
    if not auth_limits.backend().set(key, payload, ex=TTL, nx=True):
        raise denied()
    response.set_cookie(
        purpose,
        cookie,
        secure=True,
        httponly=True,
        path="/",
        samesite="lax" if purpose == STATE else "strict",
        max_age=TTL,
    )


def consume(request, purpose, state=""):
    cookie = request.cookies.get(purpose)
    if not cookie or len(cookie) > 128:
        raise denied()
    key = purpose + ":" + cookie[:64] + ":" + digest(cookie + "." + state)
    payload = auth_limits.backend().getdel(key)
    if not payload:
        raise denied()
    context, data = json.loads(oidc.cipher().decrypt(payload, ttl=TTL))
    if context != key:
        raise denied()
    return data


@router.post("/start")
def start(data: SSOStart, response: Response, db: DB) -> Authorization:
    # The slug selects a registration, never an authenticated caller or role.
    config = db.scalar(
        select(SSOProvider)
        .join(Tenant)
        .where(
            Tenant.slug == data.company_slug,
            Tenant.is_active.is_(True),
            SSOProvider.provider == data.provider,
        )
    )
    if not config:
        raise denied()
    state, nonce, verifier = token_urlsafe(32), token_urlsafe(32), token_urlsafe(64)
    flow = dict(
        tenant=config.tenant_id,
        provider=config.provider,
        revision=config.revision,
        nonce=nonce,
        verifier=verifier,
        invitation=digest(data.invitation.get_secret_value())
        if data.invitation
        else None,
    )
    try:
        url = oidc.authorization_url(config, state, nonce, verifier)
        remember(response, STATE, flow, state)
    except Exception:
        raise HTTPException(503, "Sign-in service unavailable.") from None
    return Authorization(url=url)


def redirect(success):
    path = "/sso/finish" if success else "/sso/error"
    response = RedirectResponse(path, 303, headers={"Referrer-Policy": "no-referrer"})
    response.delete_cookie(STATE, secure=True, httponly=True, samesite="lax")
    if not success:
        response.delete_cookie(TICKET, secure=True, httponly=True, samesite="strict")
    return response


@router.get("/callback", include_in_schema=False)
def callback(request: Request, db: DB):
    query = request.query_params
    if len(query.getlist("state")) != 1 or not 0 < len(query["state"]) <= 128:
        return redirect(False)
    try:
        flow = consume(request, STATE, query["state"])
    except Exception:
        return redirect(False)
    tid = flow["tenant"]
    try:
        config = db.get(SSOProvider, (tid, flow["provider"]))
        if (
            not config
            or config.revision != flow["revision"]
            or "error" in query
            or len(query.getlist("code")) != 1
            or not 0 < len(query["code"]) <= 8192
            or (
                "iss" in query
                and query.getlist("iss") != [oidc.authority(config).issuer]
            )
        ):
            raise denied()
        # Release the database connection before network I/O. The registration
        # and company are rechecked under lock when the proof is redeemed.
        db.expunge(config)
        db.rollback()
        subject, email = oidc.exchange(config, query["code"], flow)
        proof = dict(
            tenant=tid,
            provider=config.provider,
            revision=config.revision,
            identity=subject,
            invitation=flow["invitation"],
            email=email if flow["invitation"] else None,
        )
        response = redirect(True)
        remember(response, TICKET, proof)
        return response
    except Exception:
        with company_transaction(db, tid, "unauthenticated") as scope:
            scope.record("login.denied", tid)
        return redirect(False)


def account(scope, config, proof):
    db = scope.db
    tid = scope.tenant.id
    link = db.get(SSOIdentity, (tid, proof["identity"]))
    if not proof["invitation"]:
        if (
            not link
            or link.provider != config.provider
            or emergency(scope, link.user_id)
        ):
            return None
        user = scope.user(link.user_id)
        if user.is_active and user.email.rpartition("@")[2].lower() == config.domain:
            return user
        return None

    # A one-time emailed invitation may create a new ordinary account only.
    invite = db.scalar(
        select(Invitation).filter_by(
            tenant_id=tid, token_hash=proof["invitation"], first_admin=False
        )
    )
    if (
        link
        or not invite
        or invite.expires_at <= now()
        or not isinstance(proof["email"], str)
        or proof["email"].lower() != invite.email.lower()
        or invite.email.rpartition("@")[2].lower() != config.domain
        or db.scalar(select(User.id).filter_by(tenant_id=tid, email=invite.email))
    ):
        return None
    user = User(
        tenant_id=tid,
        email=invite.email,
        password_hash=hash_password(token_urlsafe(48)),
    )
    db.add(user)
    db.flush()
    db.add(
        SSOIdentity(
            tenant_id=tid,
            provider=config.provider,
            identity_hash=proof["identity"],
            user_id=user.id,
        )
    )
    db.delete(invite)
    scope.actor = user.id
    scope.record("invitation.accept", invite.id)
    scope.record("sso.link", user.id)
    return user


@router.post("/finish")
def finish(
    data: SSOFinish, request: Request, response: Response, db: DB
) -> TokenResponse:
    try:
        proof = consume(request, TICKET)
    except RedisError:
        raise HTTPException(503, "Sign-in service unavailable.") from None
    except Exception:
        raise denied() from None
    tid = proof["tenant"]
    with company_transaction(db, tid, "unauthenticated") as scope:
        config = db.get(SSOProvider, (tid, proof["provider"]))
        user = None
        if scope.tenant.is_active and config and config.revision == proof["revision"]:
            user = account(scope, config, proof)
        if not user:
            scope.record("login.denied", tid)
        else:
            scope.actor = user.id
            auth_limits.account_limit("login", scope.tenant.slug, user.email)
            verified = bool(
                user.totp_enabled
                and data.code
                and verify_factor(user, data.code.get_secret_value())
            )
            if verified or not requires_factor(db, scope.tenant, user):
                family, csrf = new_family(db, user, verified=verified)
                scope.record("login.success", family.id)
                scope.record("sso." + config.provider, user.id)
                if verified:
                    scope.record("mfa.verified", user.id)
                response.delete_cookie(
                    TICKET, secure=True, httponly=True, samesite="strict"
                )
                return session_response(db, response, family, csrf)
            scope.record("login.factor_denied", user.id)
    raise denied()
