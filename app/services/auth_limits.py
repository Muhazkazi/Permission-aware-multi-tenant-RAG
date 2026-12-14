"""Redis fixed windows expire even under sustained traffic."""

from functools import lru_cache
from hashlib import sha256
from ipaddress import ip_address

from fastapi import HTTPException, Request
from redis import Redis, RedisError

from app.core.config import get_settings

WINDOW = 300
ACCOUNT_LIMIT = 12
IP_LIMIT = 90
GROUPS = {
    "/auth/login": "login",
    "/auth/sso/start": "sso",
    "/auth/sso/finish": "sso",
    "/auth/demo/login": "login",
    "/auth/mfa/disable": "login",
    "/auth/mfa/setup": "login",
    "/auth/mfa/confirm": "login",
    "/auth/password/change": "login",
    "/auth/password-reset/request": "reset",
    "/auth/password-reset/confirm": "reset",
    "/auth/invitations/accept": "invite",
    "/admin/invitations": "invite",
}


@lru_cache
def backend():
    return Redis.from_url(
        get_settings().redis_url, socket_timeout=2, socket_connect_timeout=2
    )


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    trusted = get_settings().trusted_proxy_ip
    if trusted and peer == trusted:
        # The configured proxy must append the actual peer or overwrite this header.
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        try:
            return str(ip_address(forwarded))
        except ValueError:
            pass
    return peer


def charge(group: str, dimension: str, value: str, limit: int):
    key = (
        "rag:auth:"
        + group
        + ":"
        + dimension
        + ":"
        + sha256(value.casefold().encode()).hexdigest()
    )
    try:
        with backend().pipeline(transaction=True) as pipe:
            count, _, ttl = (
                pipe.incr(key).expire(key, WINDOW, nx=True).ttl(key).execute()
            )
    except RedisError:
        raise HTTPException(503, "Authentication service unavailable.") from None
    if count > limit:
        raise HTTPException(
            429, "Try again later.", headers={"Retry-After": str(max(1, ttl))}
        )


def account_limit(group: str, company: str, account: str):
    prefix = sha256(company.casefold().encode()).hexdigest()
    charge(group, "account:" + prefix, company + "/" + account, ACCOUNT_LIMIT)
