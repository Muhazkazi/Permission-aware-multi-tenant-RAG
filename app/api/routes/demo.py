"""Mounted only for a sample-data deployment."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.demo import PRESETS, demo_credentials, stable_id
from app.db.session import get_db_session
from app.schemas.auth import LoginRequest, TokenResponse
from app.services.auth_sessions import new_family, requires_factor
from app.services.browser_auth import credential_scope, denied, session_response

router = APIRouter(prefix="/auth/demo", include_in_schema=False)


class DemoLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preset: str = Field(max_length=64)


@router.post("/login")
def demo_login(
    data: DemoLogin,
    response: Response,
    db: Annotated[Session, Depends(get_db_session)],
) -> TokenResponse:
    settings = get_settings()
    if not settings.demo_mode:
        raise HTTPException(404)
    pair = PRESETS.get(data.preset)
    key = settings.demo_password_key
    if pair is None or not key or len(key.get_secret_value()) < 32:
        raise denied()
    company, persona = pair
    credentials = LoginRequest(
        **demo_credentials(key.get_secret_value(), company, persona)
    )
    # Password verification, account throttling and session issuance are the
    # same as ordinary sign-in. A preset can never name an arbitrary account.
    with credential_scope(db, credentials, login=True) as (scope, user):
        if (
            scope.tenant.id != stable_id(company, "tenant")
            or user.id != stable_id(company, "user/" + persona)
            or requires_factor(db, scope.tenant, user)
        ):
            scope.record("demo.denied", scope.tenant.id)
        else:
            family, csrf = new_family(db, user, verified=False)
            scope.record("demo.login", family.id)
            return session_response(db, response, family, csrf)
    raise denied()
