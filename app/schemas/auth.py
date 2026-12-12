"""Schemas for the minimal authentication API."""

from pydantic import BaseModel

from app.schemas.browser import LoginRequest as LoginRequest


class TokenResponse(BaseModel):
    """Safe response returned after successful credential verification."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int


class IdentityResponse(BaseModel):
    """Safe identity details derived from the current authenticated principal."""

    user_id: str
    tenant_id: str
    company_name: str
    email: str
    roles: list[str]
