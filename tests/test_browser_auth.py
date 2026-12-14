import sys
from datetime import timedelta
from secrets import token_urlsafe
from unittest.mock import Mock
from urllib.parse import urlsplit

import httpx
import pyotp
import pytest
from fakeredis import FakeRedis, FakeServer
from fastapi import HTTPException
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import select

from app.core.config import get_settings
from app.core.passwords import hash_password
from app.core.tokens import create_access_token, verify_access_token
from app.db.models import AdminAuditLog, LoginSession, RefreshCredential, Tenant, User
from app.integrations.mail import get_mailer
from app.main import app
from app.services import auth_limits, auth_sessions
from app.services.auth_sessions import digest, now
from app.services.browser_auth import CSRF, REFRESH
from scripts import company
from tests.test_rag_and_audit import role_for


@pytest.fixture
def browser(client):
    client.base_url = httpx.URL("https://testserver")
    return client


@pytest.fixture
def creds(credentials):
    return {
        "company_slug": "first",
        "email": credentials["email"],
        "password": credentials["password"],
    }


def login(browser, creds):
    response = browser.post("/auth/login", json=creds)
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def csrf(browser):
    return {"X-CSRF-Token": browser.cookies[CSRF]}


def identity(browser, headers):
    return browser.get("/auth/me", headers=headers).status_code


def test_slug_only_and_cookie_rotation(browser, creds, credentials, sessions):
    assert browser.post("/auth/login", json=credentials).status_code == 422
    result = browser.post("/auth/login", json=creds)
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    raw = browser.cookies[REFRESH]
    original = next(
        v for v in result.headers.get_list("set-cookie") if v.startswith(REFRESH)
    )
    assert all(
        k in original.lower()
        for k in ["httponly", "secure", "samesite=strict", "path=/"]
    )
    assert "domain=" not in original.lower() and raw not in result.text
    first = {"Authorization": "Bearer " + result.json()["access_token"]}
    proof = csrf(browser)
    rotated = browser.post("/auth/refresh", headers=proof)
    assert rotated.status_code == 200
    second = {"Authorization": "Bearer " + rotated.json()["access_token"]}
    assert second != first and browser.cookies[REFRESH] != raw
    with sessions() as db:
        old = db.get(RefreshCredential, digest(raw))
        assert old.used and db.get(RefreshCredential, raw) is None
        assert db.get(LoginSession, old.family_id).csrf_hash == digest(
            proof["X-CSRF-Token"]
        )
    current = browser.cookies[REFRESH]
    browser.cookies.set(REFRESH, raw, domain="testserver.local", path="/")
    assert browser.post("/auth/refresh", headers=proof).status_code == 401
    assert identity(browser, first) == identity(browser, second) == 401
    browser.cookies.set(REFRESH, current, domain="testserver.local", path="/")
    assert browser.post("/auth/refresh", headers=proof).status_code == 401
    with sessions() as db:
        assert db.scalar(
            select(AdminAuditLog.id).where(
                AdminAuditLog.action == "session.refresh_reuse"
            )
        )


@pytest.mark.parametrize("path", ["/auth/refresh", "/auth/logout"])
def test_cookie_endpoints_require_family_csrf(browser, creds, path):
    auth = login(browser, creds)
    for headers in (
        {},
        {"X-CSRF-Token": "wrong"},
        dict(csrf(browser), Origin="https://outside.invalid"),
    ):
        assert browser.post(path, headers=headers).status_code == 403
    assert identity(browser, auth) == 200
    browser.cookies.clear()
    assert browser.post(path, headers=auth).status_code == 401


def test_logout_scope_and_expiry(browser, creds, sessions):
    other = login(browser, creds)
    current = login(browser, creds)
    assert browser.post("/auth/logout", headers=csrf(browser)).status_code == 204
    assert REFRESH not in browser.cookies and identity(browser, current) == 401
    assert identity(browser, other) == 200
    latest = login(browser, creds)
    assert browser.post("/auth/logout-everywhere", headers=latest).status_code == 204
    assert identity(browser, other) == identity(browser, latest) == 401
    assert browser.post("/auth/refresh", headers=csrf(browser)).status_code == 401
    fresh = login(browser, creds)
    with sessions.begin() as db:
        family = db.scalars(
            select(LoginSession).where(LoginSession.revoked.is_(False))
        ).one()
        family.expires_at = now() - timedelta(seconds=1)
    assert identity(browser, fresh) == 401
    assert browser.post("/auth/refresh", headers=csrf(browser)).status_code == 401


def test_password_change_requires_current_and_revokes(browser, creds):
    auth = login(browser, creds)
    new = token_urlsafe(24)
    payload = {"current_password": "wrong", "new_password": new}
    assert browser.post("/auth/password/change", json=payload).status_code == 401
    assert (
        browser.post("/auth/password/change", headers=auth, json=payload).status_code
        == 401
    )
    payload["current_password"] = creds["password"]
    assert (
        browser.post("/auth/password/change", headers=auth, json=payload).status_code
        == 204
    )
    assert identity(browser, auth) == 401
    assert browser.post("/auth/refresh", headers=csrf(browser)).status_code == 401
    assert browser.post("/auth/login", json=creds).status_code == 401
    login(browser, dict(creds, password=new))


def test_reset_link_scope_expiry_reuse_and_audit(browser, creds, sessions, monkeypatch):
    mail = Mock()
    monkeypatch.setitem(app.dependency_overrides, get_mailer, lambda: mail)
    original = login(browser, creds)
    account = {k: v for k, v in creds.items() if k != "password"}
    request = "/auth/password-reset/request"
    confirm = "/auth/password-reset/confirm"
    absent = browser.post(request, json=dict(account, email="absent@example.test"))
    assert absent.status_code == 202 and not mail.send_reset.called

    def send():
        r = browser.post(request, json=account, headers={"Host": "elsewhere.invalid"})
        assert r.status_code == 202 and r.json() == absent.json()
        address, link = mail.send_reset.call_args.args
        assert address == account["email"] and link.startswith(
            get_settings().public_origin + "/auth/password-reset#"
        )
        return urlsplit(link).fragment

    expired = send()
    with sessions.begin() as db:
        user = db.scalars(select(User)).one()
        assert user.reset_digest == digest(expired)
        user.reset_expires = now() - timedelta(seconds=1)
    new = token_urlsafe(24)

    def reset(token):
        return browser.post(
            confirm, json={"token": token, "new_password": new}
        ).status_code

    assert reset(expired) == 400
    previous = send()
    valid = send()
    assert reset(previous) == 400
    assert reset(valid) == 204 and reset(valid) == 400
    assert identity(browser, original) == 401
    assert browser.post("/auth/login", json=creds).status_code == 401
    login(browser, dict(creds, password=new))
    with sessions() as db:
        events = list(db.scalars(select(AdminAuditLog)))
        assert "password.reset_completed" in {e.action for e in events}
        assert all(valid not in str(vars(e)) for e in events)
    form = browser.get("/auth/password-reset")
    assert form.status_code == 200 and form.headers["referrer-policy"] == "no-referrer"


@pytest.mark.parametrize("password", ["tiny", "123qweasdzxc"])
def test_new_password_policy_every_entry(browser, creds, password):
    auth = login(browser, creds)
    for path, payload in [
        ("/auth/invitations/accept", {"token": "x", "password": password}),
        ("/auth/password-reset/confirm", {"token": "x", "new_password": password}),
        (
            "/auth/password/change",
            {"current_password": creds["password"], "new_password": password},
        ),
    ]:
        res = browser.post(path, json=payload, headers=auth)
        assert res.status_code == 422 and password not in res.text


@pytest.mark.parametrize("mandatory", [True, False])
def test_mfa_enrollment_login_replay_and_recovery(
    browser, creds, mandatory, sessions, monkeypatch
):
    old = login(browser, creds)
    uid = browser.get("/auth/me", headers=old).json()["user_id"]
    if mandatory:
        role_for(sessions, uid, "admin")
        with sessions.begin() as db:
            db.scalars(select(Tenant)).one().require_admin_mfa = True
        assert identity(browser, old) == 401
        assert browser.post("/auth/login", json=creds).status_code == 401
        assert browser.post("/auth/refresh", headers=csrf(browser)).status_code == 401
    setup = browser.post("/auth/mfa/setup", json=creds)
    assert setup.status_code == 200
    key = setup.json()["secret"]
    otp = pyotp.TOTP(key)
    # Keep the verifier and both codes in sync across the confirmation request.
    timestamp = 1_800_000_000
    monkeypatch.setattr(auth_sessions, "time", Mock(time=lambda: timestamp))
    earlier = otp.at(timestamp - otp.interval)
    confirmed = browser.post("/auth/mfa/confirm", json=dict(creds, code=earlier))
    assert confirmed.status_code == 200
    codes = confirmed.json()["recovery_codes"]
    assert len(set(codes)) == 8 and identity(browser, old) == 401
    with sessions() as db:
        user = db.get(User, uid)
        assert user.totp_secret != key and codes[0] not in user.recovery_hashes
    assert browser.post("/auth/login", json=creds).status_code == 401
    fresh = otp.at(timestamp)
    login(browser, dict(creds, code=fresh))
    assert browser.post("/auth/login", json=dict(creds, code=fresh)).status_code == 401
    recovered = login(browser, dict(creds, code=codes[0]))
    assert (
        browser.post("/auth/login", json=dict(creds, code=codes[0])).status_code == 401
    )
    assert browser.post("/auth/mfa/setup", json=creds).status_code == 409
    disabled = browser.post(
        "/auth/mfa/disable",
        headers=recovered,
        json={"password": creds["password"], "code": codes[1]},
    )
    assert disabled.status_code == (403 if mandatory else 204)
    if not mandatory:
        assert identity(browser, recovered) == 401
        login(browser, creds)


def test_redis_limit_shared_and_non_sliding(monkeypatch):
    server = FakeServer()
    redis1, redis2 = FakeRedis(server=server), FakeRedis(server=server)
    monkeypatch.setattr(auth_limits, "backend", lambda: redis1)
    auth_limits.charge("login", "account", "One", 1)
    monkeypatch.setattr(auth_limits, "backend", lambda: redis2)
    key = redis2.keys()[0]
    redis2.expire(key, 9)
    with pytest.raises(HTTPException) as blocked:
        auth_limits.charge("login", "account", "ONE", 1)
    assert blocked.value.status_code == 429
    assert 0 < int(blocked.value.headers["Retry-After"]) <= 9
    redis2.expire(key, 0)
    auth_limits.charge("login", "account", "one", 1)


@pytest.mark.parametrize("path", list(auth_limits.GROUPS))
def test_ip_limits_apply_before_validation(browser, monkeypatch, path):
    monkeypatch.setattr(auth_limits, "IP_LIMIT", 1)
    browser.post(path, json={})
    assert (
        browser.post(
            path, json={}, headers={"X-Forwarded-For": "192.0.2.2"}
        ).status_code
        == 429
    )


def test_account_limits_and_redis_outage(browser, creds, monkeypatch):
    monkeypatch.setattr(auth_limits, "ACCOUNT_LIMIT", 1)
    assert (
        browser.post("/auth/login", json=dict(creds, password="invalid")).status_code
        == 401
    )
    assert browser.post("/auth/login", json=creds).status_code == 429
    account = {k: v for k, v in creds.items() if k != "password"}
    assert (
        browser.post(
            "/auth/password-reset/request",
            json=dict(account, email="absent@example.test"),
        ).status_code
        == 202
    )
    assert (
        browser.post(
            "/auth/password-reset/request",
            json=dict(account, email="ABSENT@example.test"),
        ).status_code
        == 429
    )
    monkeypatch.setattr(auth_limits, "backend", Mock(side_effect=RedisConnectionError))
    assert browser.post("/auth/login", json=creds).status_code == 503


def test_trusted_proxy_only_uses_appended_peer(monkeypatch):
    from starlette.requests import Request

    monkeypatch.setenv("TRUSTED_PROXY_IP", "127.0.0.2")
    get_settings.cache_clear()

    def address(peer):
        return auth_limits.client_ip(
            Request(
                {
                    "type": "http",
                    "client": (peer, 80),
                    "headers": [(b"x-forwarded-for", b"192.0.2.99, 192.0.2.11")],
                }
            )
        )

    try:
        assert address("127.0.0.1") == "127.0.0.1"
        assert address("127.0.0.2") == "192.0.2.11"
    finally:
        get_settings.cache_clear()


def test_self_service_cannot_cross_companies(browser, creds, sessions, monkeypatch):
    password = token_urlsafe(24)
    with sessions.begin() as db:
        db.add(
            User(
                tenant=Tenant(name="Second", slug="second"),
                email=creds["email"],
                password_hash=hash_password(password),
            )
        )
    first = login(browser, creds)
    first_cookie, first_proof = browser.cookies[REFRESH], browser.cookies[CSRF]
    other_creds = dict(creds, company_slug="second", password=password)
    second = login(browser, other_creds)
    # Even a correctly signed token needs a family belonging to its subject and tenant.
    a = verify_access_token(first["Authorization"].split()[1])
    b = verify_access_token(second["Authorization"].split()[1])
    mixed = create_access_token(
        user_id=b.subject, tenant_id=b.tenant_id, session_id=a.session_id
    )
    assert identity(browser, {"Authorization": "Bearer " + mixed}) == 401
    browser.cookies.set(REFRESH, first_cookie, domain="testserver.local", path="/")
    assert browser.post("/auth/refresh", headers=csrf(browser)).status_code == 403
    browser.cookies.set(CSRF, first_proof, domain="testserver.local", path="/")
    assert browser.post("/auth/refresh", headers=csrf(browser)).status_code == 200
    assert (
        browser.post(
            "/auth/logout-everywhere", headers=first, json={"tenant_id": b.tenant_id}
        ).status_code
        == 204
    )
    assert identity(browser, second) == 200
    assert (
        browser.post(
            "/auth/mfa/setup", json=dict(creds, company_slug="second")
        ).status_code
        == 401
    )
    assert (
        browser.post(
            "/auth/mfa/confirm", json=dict(creds, company_slug="second", code="123456")
        ).status_code
        == 401
    )
    mail = Mock()
    monkeypatch.setitem(app.dependency_overrides, get_mailer, lambda: mail)
    r = browser.post(
        "/auth/password-reset/request",
        json={"company_slug": "first", "email": creds["email"]},
    )
    assert r.status_code == 202
    raw = urlsplit(mail.send_reset.call_args.args[1]).fragment
    assert (
        browser.post(
            "/auth/password-reset/confirm",
            json={
                "token": raw,
                "new_password": token_urlsafe(24),
                "tenant_id": b.tenant_id,
            },
        ).status_code
        == 422
    )
    assert (
        browser.post(
            "/auth/password-reset/confirm",
            json={"token": raw, "new_password": token_urlsafe(24)},
        ).status_code
        == 204
    )
    assert identity(browser, second) == 200
    login(browser, other_creds)


def test_suspension_is_permanent_for_existing_sessions(
    browser, creds, sessions, monkeypatch
):
    auth = login(browser, creds)
    tenant = browser.get("/auth/me", headers=auth).json()["tenant_id"]
    monkeypatch.setattr(company, "get_session_factory", lambda: sessions)
    for action in ("suspend", "reactivate"):
        monkeypatch.setattr(sys, "argv", ["company", action, "--tenant", tenant])
        company.main()
        assert identity(browser, auth) == 401
        assert browser.post("/auth/refresh", headers=csrf(browser)).status_code == 401
    login(browser, creds)


def test_disabled_account_cannot_use_recovery_or_factors(
    browser, creds, sessions, monkeypatch
):
    mail = Mock()
    monkeypatch.setitem(app.dependency_overrides, get_mailer, lambda: mail)
    auth = login(browser, creds)
    acct = {"company_slug": "first", "email": creds["email"]}
    assert browser.post("/auth/password-reset/request", json=acct).status_code == 202
    raw = urlsplit(mail.send_reset.call_args.args[1]).fragment
    with sessions.begin() as db:
        db.scalars(select(User)).one().is_active = False
    assert browser.post("/auth/password-reset/request", json=acct).status_code == 202
    assert mail.send_reset.call_count == 1
    assert (
        browser.post(
            "/auth/password-reset/confirm",
            json={"token": raw, "new_password": token_urlsafe(24)},
        ).status_code
        == 400
    )
    for path, payload in [
        ("mfa/setup", creds),
        ("mfa/confirm", dict(creds, code="123456")),
        ("mfa/disable", {"password": creds["password"], "code": "123456"}),
        (
            "password/change",
            {"current_password": creds["password"], "new_password": token_urlsafe(24)},
        ),
        ("logout-everywhere", {}),
        ("logout", {}),
        ("refresh", {}),
    ]:
        assert (
            browser.post(
                "/auth/" + path, json=payload, headers={**auth, **csrf(browser)}
            ).status_code
            == 401
        )


def test_invitation_recipient_limit(browser, creds, sessions, monkeypatch):
    auth = login(browser, creds)
    uid = browser.get("/auth/me", headers=auth).json()["user_id"]
    role_for(sessions, uid, "admin")
    auth = login(browser, creds)
    mail = Mock()
    monkeypatch.setitem(app.dependency_overrides, get_mailer, lambda: mail)
    monkeypatch.setattr(auth_limits, "ACCOUNT_LIMIT", 1)
    req = {"email": "invite@example.test"}
    assert browser.post("/admin/invitations", json=req, headers=auth).status_code == 204
    assert browser.post("/admin/invitations", json=req, headers=auth).status_code == 429
    assert mail.send.call_count == 1
