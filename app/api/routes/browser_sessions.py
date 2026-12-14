"""Same-origin browser session, recovery and MFA endpoints."""

from datetime import timedelta
from secrets import token_urlsafe
from typing import Annotated

import pyotp
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Request,
    Response,
)
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal
from app.core.config import get_settings
from app.core.passwords import hash_password, verify_password
from app.core.principal import AuthenticatedPrincipal
from app.db.models import SSOPolicy, Tenant, User
from app.db.session import get_db_session
from app.integrations.mail import InvitationMailer, get_mailer
from app.schemas.auth import TokenResponse
from app.schemas.browser import (
    Account,
    ChangePassword,
    ConfirmFactor,
    Credentials,
    DisableFactor,
    ResetConfirm,
)
from app.services.auth_limits import account_limit
from app.services.auth_sessions import (
    cipher,
    digest,
    now,
    revoke_sessions,
    verify_factor,
)
from app.services.browser_auth import (
    bearer_scope,
    cookie_operation,
    credential_scope,
    denied,
)
from app.services.management import company_transaction

router = APIRouter(prefix="/auth", tags=["authentication"])
DB = Annotated[Session, Depends(get_db_session)]
Principal = Annotated[AuthenticatedPrincipal, Depends(get_current_principal)]


@router.post("/refresh")
def refresh(request: Request, response: Response, db: DB) -> TokenResponse:
    return cookie_operation(db, request, response, logout=False)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: DB) -> None:
    cookie_operation(db, request, response, logout=True)


@router.post("/logout-everywhere", status_code=204)
def logout_everywhere(principal: Principal, db: DB) -> None:
    with bearer_scope(db, principal) as (scope, user):
        revoke_sessions(db, user.tenant_id, user.id)
        scope.record("session.logout_everywhere", user.id)


@router.post("/password/change", status_code=204)
def change_password(data: ChangePassword, principal: Principal, db: DB) -> None:
    with bearer_scope(db, principal) as (scope, user):
        account_limit("login", scope.tenant.slug, user.email)
        if verify_password(
            data.current_password.get_secret_value(), user.password_hash
        ):
            user.password_hash = hash_password(data.new_password.get_secret_value())
            revoke_sessions(db, user.tenant_id, user.id)
            scope.record("password.change", user.id)
            return
        scope.record("password.change_denied", user.id)
    raise denied()


@router.post("/mfa/setup")
def setup_mfa(data: Credentials, db: DB) -> dict[str, str]:
    with credential_scope(db, data, login=False) as (scope, user):
        if user.totp_enabled:
            raise HTTPException(409, "Already enrolled.")
        secret = pyotp.random_base32()
        user.totp_secret = cipher().encrypt(secret.encode()).decode()
        scope.record("mfa.setup", user.id)
        return {
            "secret": secret,
            "uri": pyotp.TOTP(secret).provisioning_uri(
                name=user.email, issuer_name=scope.tenant.slug
            ),
        }


@router.post("/mfa/confirm")
def confirm_mfa(data: ConfirmFactor, db: DB) -> dict[str, list[str]]:
    with credential_scope(db, data, login=False) as (scope, user):
        if not user.totp_enabled and verify_factor(user, data.code.get_secret_value()):
            codes = [token_urlsafe(18) for _ in range(8)]
            user.totp_enabled = True
            user.recovery_hashes = [digest(code) for code in codes]
            revoke_sessions(db, user.tenant_id, user.id)
            scope.record("mfa.enabled", user.id)
            return {"recovery_codes": codes}
        scope.record("mfa.confirm_denied", user.id)
    raise denied()


@router.post("/mfa/disable", status_code=204)
def disable_mfa(data: DisableFactor, principal: Principal, db: DB) -> None:
    with bearer_scope(db, principal) as (scope, user):
        account_limit("login", scope.tenant.slug, user.email)
        policy = db.get(SSOPolicy, scope.tenant.id)
        if policy and policy.break_glass_id == user.id:
            raise HTTPException(403, "Emergency admins require a second factor.")
        if scope.tenant.require_admin_mfa and db.scalar(
            scope.admins().where(User.id == user.id)
        ):
            raise HTTPException(403, "Company policy requires a second factor.")
        if (
            user.totp_enabled
            and verify_password(data.password.get_secret_value(), user.password_hash)
            and verify_factor(user, data.code.get_secret_value())
        ):
            user.totp_enabled = False
            user.totp_secret = user.totp_counter = user.recovery_hashes = None
            revoke_sessions(db, user.tenant_id, user.id)
            scope.record("mfa.disabled", user.id)
            return
        scope.record("mfa.disable_denied", user.id)
    raise denied()


def deliver_reset(mail, email, link):
    try:
        mail.send_reset(email, link)
    except Exception:
        # SMTP errors may contain addresses or message contents.
        import logging

        logging.getLogger(__name__).error("Password reset email delivery failed")


@router.post("/password-reset/request", status_code=202)
def request_reset(
    data: Account,
    db: DB,
    background: BackgroundTasks,
    mail: Annotated[InvitationMailer, Depends(get_mailer)],
) -> dict[str, str]:
    account_limit("reset", data.company_slug, data.email)
    tid = db.scalar(select(Tenant.id).where(Tenant.slug == data.company_slug))
    if tid:
        with company_transaction(db, tid, "unauthenticated") as scope:
            user = db.scalar(
                select(User).where(
                    User.tenant_id == tid,
                    User.email == data.email,
                    User.is_active.is_(True),
                )
            )
            if user and scope.tenant.is_active:
                secret = token_urlsafe(32)
                user.reset_digest = digest(secret)
                user.reset_expires = now() + timedelta(minutes=20)
                link = get_settings().public_origin + "/auth/password-reset#" + secret
                scope.record("password.reset_requested", user.id)
                background.add_task(deliver_reset, mail, user.email, link)
    return {"detail": "If the account is eligible, you will receive an email."}


@router.post("/password-reset/confirm", status_code=204)
def finish_reset(data: ResetConfirm, db: DB) -> None:
    hashed = digest(data.token.get_secret_value())
    tid = db.scalar(select(User.tenant_id).where(User.reset_digest == hashed))
    if tid:
        with company_transaction(db, tid, "unauthenticated") as scope:
            user = db.scalar(
                select(User).where(User.reset_digest == hashed, User.tenant_id == tid)
            )
            if user:
                account_limit("reset", scope.tenant.slug, user.email)
                if (
                    user.is_active
                    and scope.tenant.is_active
                    and user.reset_expires
                    and user.reset_expires > now()
                ):
                    user.password_hash = hash_password(
                        data.new_password.get_secret_value()
                    )
                    revoke_sessions(db, tid, user.id)
                    scope.actor = user.id
                    scope.record("password.reset_completed", user.id)
                    return
                scope.record("password.reset_denied", user.id)
    raise HTTPException(400, "Invalid or expired reset link.")


@router.get("/password-reset", response_class=HTMLResponse, include_in_schema=False)
def reset_form():
    nonce = token_urlsafe(24)
    return HTMLResponse(
        """<!doctype html><html lang="en"><meta charset="utf-8">
<title>Reset password</title><h1>Reset your password</h1>
<form><label>New password <input type="password" required minlength="12"
maxlength="1024" autocomplete="new-password"></label>
<button>Reset password</button></form>
<p role="status"></p><script nonce="NONCE">
const token=location.hash.slice(1);
history.replaceState(null,"",location.pathname);
document.querySelector("form").onsubmit=async event=>{
  event.preventDefault();
  const input=document.querySelector("input");
  try {
    const res=await fetch("/auth/password-reset/confirm",{method:"POST",
      headers:{"Content-Type":"application/json"},credentials:"omit",
      body:JSON.stringify({token,new_password:input.value})});
    document.querySelector("p").textContent=res.ok?"Password changed. You can sign in.":
      res.status===422?"Choose a less common password of at least 12 characters.":
      "Reset unsuccessful. Request a new link or try again later.";
  } catch { document.querySelector("p").textContent="Connection failed. Try again."; }
  input.value="";
};</script></html>""".replace("NONCE", nonce),
        headers={
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": (
                f"default-src 'none'; script-src 'nonce-{nonce}'; "
                "connect-src 'self'; form-action 'none'; frame-ancestors 'none'; "
                "base-uri 'none'"
            ),
        },
    )
