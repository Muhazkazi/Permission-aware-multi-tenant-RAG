"""Fixed OIDC authorities. Endpoints and key sources never come from a token."""

import json
from dataclasses import dataclass
from secrets import compare_digest
from uuid import UUID

import httpx
import jwt
from authlib.integrations.httpx_client import OAuth2Client
from cryptography.fernet import Fernet

from app.core.config import get_settings
from app.db.models import SSOProvider
from app.services.auth_sessions import digest


@dataclass(frozen=True)
class Authority:
    issuer: str
    authorize: str
    token: str
    keys: str


def authority(config: SSOProvider):
    if config.provider == "google" and not config.directory_id:
        return Authority(
            "https://accounts.google.com",
            "https://accounts.google.com/o/oauth2/v2/auth",
            "https://oauth2.googleapis.com/token",
            "https://www.googleapis.com/oauth2/v3/certs",
        )
    if config.provider == "microsoft" and config.directory_id:
        tenant = UUID(config.directory_id)
        base = f"https://login.microsoftonline.com/{tenant}"
        return Authority(
            base + "/v2.0",
            base + "/oauth2/v2.0/authorize",
            base + "/oauth2/v2.0/token",
            base + "/discovery/v2.0/keys",
        )
    raise ValueError("Invalid authority.")


def cipher():
    key = get_settings().sso_encryption_key
    if not key:
        raise ValueError("SSO is not configured.")
    return Fernet(key.get_secret_value().encode())


def binding(config):
    return [config.tenant_id, authority(config).issuer, config.client_id, config.domain]


def encrypt_secret(config, secret):
    return cipher().encrypt(json.dumps([binding(config), secret]).encode()).decode()


def client(config, *, exchange=False):
    secret = None
    if exchange:
        context, secret = json.loads(cipher().decrypt(config.encrypted_secret.encode()))
        if context != binding(config) or not secret:
            raise ValueError("Invalid registration.")
    return OAuth2Client(
        config.client_id,
        secret,
        redirect_uri=get_settings().public_origin + "/auth/sso/callback",
        scope="openid email profile",
        code_challenge_method="S256",
        token_endpoint_auth_method="client_secret_post",
        timeout=8,
        follow_redirects=False,
        trust_env=False,
    )


def authorization_url(config, state, nonce, verifier):
    with client(config) as oauth:
        url, _ = oauth.create_authorization_url(
            authority(config).authorize,
            state=state,
            code_verifier=verifier,
            nonce=nonce,
            prompt="select_account",
            response_mode="query",
        )
        return url


def identity_hash(config, subject):
    if (
        not isinstance(subject, str)
        or not 1 <= len(subject) <= 255
        or not subject.isascii()
        or not subject.strip()
    ):
        raise ValueError("Invalid subject.")
    return digest(json.dumps([authority(config).issuer, subject]))


def signing_key(token, source):
    header = jwt.get_unverified_header(token)
    kid = header.get("kid")
    if not isinstance(kid, str) or not kid or header["alg"] != "RS256":
        raise ValueError("Invalid token header.")
    response = httpx.get(
        source.keys, timeout=5, trust_env=False, follow_redirects=False
    )
    response.raise_for_status()
    (key,) = [
        k
        for k in response.json()["keys"]
        if k.get("kid") == kid
        and k.get("kty") == "RSA"
        and k.get("alg", "RS256") == "RS256"
        and k.get("use", "sig") == "sig"
        and k.get("issuer", source.issuer)
        in (source.issuer, "https://login.microsoftonline.com/{tenantid}/v2.0")
    ]
    return jwt.PyJWK.from_dict(key, algorithm="RS256").key


def exchange(config, code, flow):
    source = authority(config)
    with client(config, exchange=True) as oauth:
        token = oauth.fetch_token(
            source.token,
            grant_type="authorization_code",
            code=code,
            code_verifier=flow["verifier"],
        )["id_token"]
    claims = jwt.decode(
        token,
        signing_key(token, source),
        algorithms=["RS256"],
        audience=config.client_id,
        issuer=source.issuer,
        options={"require": ["iss", "sub", "aud", "exp", "iat", "nonce"]},
    )
    if (
        claims["iss"] != source.issuer
        or not compare_digest(claims["nonce"], flow["nonce"])
        or claims.get("azp", config.client_id) != config.client_id
        or (
            isinstance(claims["aud"], list)
            and len(claims["aud"]) > 1
            and "azp" not in claims
        )
        or type(claims["iat"]) is not int
        or type(claims["exp"]) is not int
    ):
        raise ValueError("Invalid claims.")
    if config.provider == "google":
        if (
            claims.get("hd") != config.domain
            or claims.get("email_verified") is not True
        ):
            raise ValueError("Invalid workspace.")
    elif claims.get("tid") != config.directory_id:
        raise ValueError("Invalid directory.")
    # A Microsoft email can change. Never look up or link an account by it.
    # For invitations require possession of the independent mailed capability.
    subject = identity_hash(config, claims["sub"])
    return subject, claims.get("email")
