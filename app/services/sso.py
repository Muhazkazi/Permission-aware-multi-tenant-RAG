"""Operator-managed company registration and account binding under the tenant lock."""

import hmac
import re
from uuid import UUID, uuid4

import dns.resolver
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import SSOIdentity, SSOPolicy, SSOProvider, User
from app.services.auth_sessions import revoke_sessions
from app.services.management import ManagementError
from app.services.oidc import encrypt_secret, identity_hash


def challenge(tenant_id, domain):
    if len(domain) > 240 or not re.fullmatch(
        r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", domain
    ):
        raise ValueError("Invalid domain.")
    key = get_settings().sso_encryption_key
    if not key:
        raise ValueError("Missing SSO key.")
    value = hmac.digest(
        key.get_secret_value().encode(),
        f"rag-domain-v1/{tenant_id}/{domain}".encode(),
        "sha256",
    )
    return "_rag-sso." + domain + ".", "rag-verification=" + value.hex()


def configure(scope, name, domain, client_id, secret, directory_id=None):
    tid = scope.tenant.id
    host, expected = challenge(tid, domain)
    if not any(
        b"".join(txt.strings) == expected.encode()
        for txt in dns.resolver.resolve(host, "TXT", lifetime=5)
    ):
        raise ManagementError(400, "Domain verification failed.")
    if (
        not client_id.strip()
        or len(client_id) > 255
        or not secret.strip()
        or len(secret) > 4096
    ):
        raise ValueError("Invalid credentials.")
    directory = str(UUID(directory_id)) if name == "microsoft" else None
    config = scope.db.get(SSOProvider, (tid, name))
    if config is None:
        config = SSOProvider(tenant_id=tid, provider=name)
        scope.db.add(config)
    elif (config.domain, config.client_id, config.directory_id) != (
        domain,
        client_id,
        directory,
    ):
        if scope.db.scalar(
            select(SSOIdentity.user_id).filter_by(tenant_id=tid, provider=name).limit(1)
        ):
            raise ManagementError(
                409, "Remove provider links before changing registration."
            )
    config.domain, config.client_id, config.directory_id = domain, client_id, directory
    config.encrypted_secret = encrypt_secret(config, secret)
    config.revision = str(uuid4())
    scope.record("sso.configure", name)


def emergency(scope, uid):
    policy = scope.db.get(SSOPolicy, scope.tenant.id)
    return policy and policy.break_glass_id == uid


def set_link(scope, name, uid, subject=None):
    tid = scope.tenant.id
    user = scope.user(uid)
    config = scope.db.get(SSOProvider, (tid, name))
    if not config:
        raise ManagementError(404, "Provider unavailable.")
    if subject is None:
        link = scope.db.scalar(
            select(SSOIdentity).filter_by(tenant_id=tid, user_id=user.id, provider=name)
        )
        if not link:
            raise ManagementError(404, "No account link.")
        scope.db.delete(link)
        revoke_sessions(scope.db, tid, user.id)
        scope.record("sso.unlink", user.id)
    else:
        if (
            not user.is_active
            or emergency(scope, user.id)
            or user.email.rpartition("@")[2].lower() != config.domain
        ):
            raise ManagementError(409, "Account is ineligible.")
        scope.db.add(
            SSOIdentity(
                tenant_id=tid,
                provider=name,
                user_id=user.id,
                identity_hash=identity_hash(config, subject),
            )
        )
        scope.record("sso.link", user.id)
    # Old pending sign-ins cannot cross a reassignment.
    config.revision = str(uuid4())


def set_policy(scope, uid):
    tid = scope.tenant.id
    policy = scope.db.get(SSOPolicy, tid)
    if uid is None:
        if policy:
            scope.db.delete(policy)
        scope.record("sso.optional", tid)
    else:
        user = scope.user(uid)
        if (
            not user.totp_enabled
            or not user.totp_secret
            or not scope.db.scalar(scope.admins().where(User.id == user.id))
            or scope.db.scalar(
                select(SSOIdentity.provider)
                .filter_by(tenant_id=tid, user_id=user.id)
                .limit(1)
            )
            or not scope.db.scalar(
                select(SSOProvider.provider).filter_by(tenant_id=tid).limit(1)
            )
        ):
            raise ManagementError(
                409,
                "Select an active, local-only admin with MFA and configure a provider.",
            )
        if not policy:
            policy = SSOPolicy(tenant_id=tid)
            scope.db.add(policy)
        policy.break_glass_id = user.id
        scope.record("sso.required", user.id)
    revoke_sessions(scope.db, tid)
