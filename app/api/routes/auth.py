"""Minimal login and identity endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.principal import AuthenticatedPrincipal
from app.db.session import get_db_session
from app.schemas.auth import IdentityResponse, LoginRequest, TokenResponse
from app.services.auth_sessions import new_family, requires_factor, verify_factor
from app.services.browser_auth import credential_scope, denied, session_response

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/login", response_model=TokenResponse)
def login(
    credentials: LoginRequest,
    response: Response,
    session: Annotated[Session, Depends(get_db_session)],
) -> TokenResponse:
    """Verify tenant-scoped credentials and issue a short-lived access token."""

    with credential_scope(session, credentials, login=True) as (scope, user):
        verified = bool(
            user.totp_enabled
            and credentials.code
            and verify_factor(user, credentials.code.get_secret_value())
        )
        if verified or not requires_factor(session, scope.tenant, user):
            family, csrf = new_family(session, user, verified=verified)
            scope.record("login.success", family.id)
            if verified:
                scope.record("mfa.verified", user.id)
            return session_response(session, response, family, csrf)
        scope.record("login.factor_denied", user.id)
    raise denied()


@router.get("/me", response_model=IdentityResponse)
def get_identity(
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_principal)],
) -> IdentityResponse:
    """Return safe current identity data from database-resolved authorization state."""

    return IdentityResponse(
        user_id=principal.user.id,
        tenant_id=principal.tenant_id,
        company_name=principal.tenant.name,
        email=principal.user.email,
        roles=sorted(principal.role_names),
    )
