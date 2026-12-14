"""Real OIDC client, local signed tokens and a transport-only mock provider."""

import base64
import hashlib
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import jwt
import pyotp
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import SecretStr
from sqlalchemy import select

from app.api.routes.sso import STATE, TICKET
from app.core.config import get_settings
from app.core.passwords import hash_password
from app.db.models import (
    AdminAuditLog,
    LoginSession,
    SSOIdentity,
    SSOProvider,
    Tenant,
    User,
    UserRole,
)
from app.services import sso
from app.services.auth_sessions import cipher
from app.services.management import (
    ManagementError,
    company_transaction,
    issue_invite,
    set_active,
    set_membership,
)
from tests.test_browser_auth import browser as browser
from tests.test_browser_auth import creds as creds
from tests.test_browser_auth import csrf, identity, login
from tests.test_rag_and_audit import role_for


@pytest.fixture(scope="module")
def keys():
    return [
        rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2)
    ]


class Provider:
    def __init__(self, browser, keys):
        self.browser = browser
        self.private = keys[0]
        self.key = jwt.algorithms.RSAAlgorithm.to_jwk(
            keys[0].public_key(), as_dict=True
        )
        self.changes = {}
        self.calls = []
        self.exchanged = False

    def start(self, name="google", slug="first", **kwargs):
        self.name = name
        response = self.browser.post(
            "/auth/sso/start",
            json={
                "provider": name,
                "company_slug": slug,
                **kwargs,
            },
        )
        assert response.status_code == 200
        url = urlsplit(response.json()["url"])
        assert url.scheme == "https" and url.hostname == (
            "accounts.google.com" if name == "google" else "login.microsoftonline.com"
        )
        params = {k: v[0] for k, v in parse_qs(url.query).items()}
        assert (
            params["response_type"] == "code"
            and params["code_challenge_method"] == "S256"
        )
        assert params["redirect_uri"] == "https://testserver/auth/sso/callback"
        assert not {"code_verifier", "client_secret", "invitation"}.intersection(params)
        self.params = params
        self.exchanged = False
        return params["state"]

    def callback(self, state=None):
        result = self.browser.get(
            "/auth/sso/callback",
            params={
                "state": state or self.params["state"],
                "code": "private-code",
            },
            follow_redirects=False,
        )
        assert result.status_code == 303
        assert result.headers["referrer-policy"] == "no-referrer"
        return result.headers["location"]

    def finish(self, **kwargs):
        return self.browser.post("/auth/sso/finish", json=kwargs)

    def handle(self, request):
        self.calls.append(str(request.url))
        if request.method == "GET":
            return httpx.Response(200, json={"keys": [dict(self.key, kid="active")]})
        form = parse_qs(request.content.decode())
        verifier = form["code_verifier"][0]
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        self.exchanged = (
            form["grant_type"] == ["authorization_code"]
            and form["code"] == ["private-code"]
            and form["client_secret"] == ["client-secret"]
            and form["redirect_uri"] == [self.params["redirect_uri"]]
            and self.params["code_challenge"] == challenge
        )
        stamp = int(time.time())
        issuer = (
            "https://accounts.google.com"
            if self.name == "google"
            else (f"https://login.microsoftonline.com/{self.directory}/v2.0")
        )
        claims = dict(
            iss=issuer,
            sub="CaseSensitive",
            aud="application",
            tid=self.directory,
            iat=stamp,
            exp=stamp + 300,
            nonce=self.params["nonce"],
            roles=["admin"],
            hd="example.test",
            email="reader@example.test",
            email_verified=True,
        )
        claims.update(self.changes)
        token = jwt.encode(
            claims, self.private, algorithm="RS256", headers={"kid": "active"}
        )
        return httpx.Response(
            200,
            json={"id_token": token, "access_token": "unused", "token_type": "Bearer"},
        )


@pytest.fixture
def provider(browser, sessions, credentials, monkeypatch, keys):
    settings = get_settings()
    monkeypatch.setattr(
        settings, "sso_encryption_key", SecretStr(Fernet.generate_key().decode())
    )
    monkeypatch.setattr(settings, "public_origin", "https://testserver")
    mock = Provider(browser, keys)
    mock.tid = credentials["tenant_id"]
    mock.directory = str(uuid4())
    monkeypatch.setattr(
        httpx.HTTPTransport, "handle_request", lambda _, request: mock.handle(request)
    )
    domain = "example.test"
    host, txt = sso.challenge(mock.tid, domain)

    def resolve(record, kind, **kwargs):
        assert record == host and kind == "TXT"
        return [SimpleNamespace(strings=[txt.encode()])]

    monkeypatch.setattr(sso.dns.resolver, "resolve", resolve)
    with sessions() as db:
        mock.uid = db.scalar(select(User.id))
        for name in ("google", "microsoft"):
            with company_transaction(db, mock.tid, "operator") as scope:
                sso.configure(
                    scope, name, domain, "application", "client-secret", mock.directory
                )
            with company_transaction(db, mock.tid, "operator") as scope:
                sso.set_link(scope, name, mock.uid, "CaseSensitive")
    return mock


@pytest.mark.parametrize("name", ["google", "microsoft"])
def test_sign_in_and_deactivation(provider, name, sessions, browser, caplog):
    role_for(sessions, provider.uid, "reader")
    provider.start(name)
    assert provider.callback() == "/sso/finish"
    assert provider.exchanged
    result = provider.finish()
    assert result.status_code == 200
    auth = {"Authorization": "Bearer " + result.json()["access_token"]}
    me = browser.get("/auth/me", headers=auth).json()
    assert me["roles"] == ["reader"] and me["user_id"] == provider.uid
    assert "private-code" not in caplog.text and "client-secret" not in caplog.text
    with sessions() as db, company_transaction(db, provider.tid, "operator") as scope:
        assert (
            "client-secret"
            not in db.get(SSOProvider, (provider.tid, name)).encrypted_secret
        )
        set_active(scope, provider.uid, False)
    assert identity(browser, auth) == 401
    assert browser.post("/auth/refresh", headers=csrf(browser)).status_code == 401
    provider.start(name)
    assert provider.callback() == "/sso/finish"
    assert provider.finish().status_code == 401


@pytest.mark.parametrize(
    "name,changes",
    [
        ("google", {"hd": "foreign.test"}),
        ("google", {"email_verified": False}),
        ("google", {"iss": "https://foreign.test"}),
        ("google", {"aud": "wrong"}),
        ("google", {"azp": "wrong"}),
        ("google", {"nonce": "wrong"}),
        ("google", {"exp": 1}),
        ("google", {"sub": ""}),
        ("google", {"iat": 9999999999}),
        ("microsoft", {"tid": str(uuid4())}),
        ("microsoft", {"tid": None}),
        ("microsoft", {"iss": "https://login.microsoftonline.com/common/v2.0"}),
        ("microsoft", {"aud": ["application", "foreign"], "azp": "foreign"}),
        ("microsoft", {"bad_signature": True}),
    ],
)
def test_invalid_claims_and_forgery(provider, keys, name, changes, sessions):
    provider.changes = changes
    if "bad_signature" in changes:
        provider.private = keys[1]
    provider.start(name)
    assert provider.callback() == "/sso/error"
    assert provider.exchanged
    assert provider.finish().status_code == 401
    with sessions() as db:
        assert not db.scalar(select(LoginSession.id))
        assert db.scalar(select(AdminAuditLog.id).filter_by(action="login.denied"))


def test_state_cookie_and_ticket_replay(provider, browser):
    state = provider.start()
    cookie = browser.cookies[STATE]
    browser.cookies.clear()
    assert provider.callback(state) == "/sso/error"
    browser.cookies.set(STATE, cookie, domain="testserver.local", path="/")
    assert provider.callback("wrong") == "/sso/error"
    assert not provider.calls
    browser.cookies.set(STATE, cookie, domain="testserver.local", path="/")
    assert provider.callback() == "/sso/finish"
    ticket = browser.cookies[TICKET]
    assert provider.finish().status_code == 200
    browser.cookies.set(TICKET, ticket, domain="testserver.local", path="/")
    assert provider.finish().status_code == 401
    browser.cookies.set(STATE, cookie, domain="testserver.local", path="/")
    assert provider.callback() == "/sso/error"
    assert len(provider.calls) == 2


@pytest.mark.parametrize("name", ["google", "microsoft"])
def test_same_email_and_case_folded_subject_cannot_take_account(
    provider, name, sessions
):
    provider.changes = {
        "sub": "casesensitive",
        "preferred_username": "reader@example.test",
    }
    provider.start(name)
    assert provider.callback() == "/sso/finish"
    assert provider.finish().status_code == 401
    with sessions() as db:
        assert not db.scalar(select(LoginSession.id))
        assert len(db.scalars(select(User)).all()) == 1


def test_invitation_requires_matching_capability_and_provider(
    provider, sessions, browser
):
    with sessions() as db, company_transaction(db, provider.tid, "admin") as scope:
        invite = issue_invite(scope, "new@example.test")
    provider.changes = {"sub": "new"}
    provider.start(invitation=invite)
    assert provider.callback() == "/sso/finish"
    assert provider.finish().status_code == 401
    provider.changes["email"] = "new@example.test"
    provider.start(invitation=invite)
    assert provider.callback() == "/sso/finish"
    result = provider.finish()
    assert result.status_code == 200
    me = browser.get(
        "/auth/me", headers={"Authorization": "Bearer " + result.json()["access_token"]}
    ).json()
    assert me["email"] == "new@example.test" and me["roles"] == []
    provider.changes["sub"] = "different"
    provider.start(invitation=invite)
    assert provider.callback() == "/sso/finish"
    assert provider.finish().status_code == 401


def test_cross_company_rejected_even_using_same_client_and_domain(
    provider, sessions, browser, monkeypatch
):
    with sessions.begin() as db:
        other = Tenant(name="Other", slug="other")
        db.add(other)
        db.flush()
        tid = other.id
        db.add(User(tenant_id=tid, email="reader@example.test", password_hash="unused"))
    with (
        sessions() as db,
        pytest.raises(ManagementError),
        company_transaction(db, tid, "operator") as scope,
    ):
        sso.configure(scope, "google", "example.test", "application", "other-secret")
    _, txt = sso.challenge(tid, "example.test")
    monkeypatch.setattr(
        sso.dns.resolver,
        "resolve",
        lambda *a, **k: [SimpleNamespace(strings=[txt.encode()])],
    )
    with sessions() as db, company_transaction(db, tid, "operator") as scope:
        sso.configure(scope, "google", "example.test", "application", "client-secret")
        invite = issue_invite(scope, "invite@example.test")
    with (
        sessions() as db,
        pytest.raises(ManagementError),
        company_transaction(db, tid, "operator") as scope,
    ):
        sso.set_link(scope, "google", provider.uid, "CaseSensitive")
    provider.start(slug="other")
    assert provider.callback() == "/sso/finish"
    assert provider.finish().status_code == 401
    provider.changes = dict(sub="different", email="invite@example.test")
    provider.start(invitation=invite)
    assert provider.callback() == "/sso/finish"
    assert provider.finish().status_code == 401
    assert (
        browser.post(
            "/auth/sso/start",
            json=dict(company_slug="first", provider="google", tenant_id=tid),
        ).status_code
        == 422
    )
    assert (
        browser.post("/auth/sso/finish", json={"roles": ["admin"]}).status_code == 422
    )
    assert browser.post("/auth/sso/finish", json={}).status_code == 401


def test_policy_and_protected_emergency_account(provider, sessions, browser, creds):
    old = login(browser, creds)
    secret = pyotp.random_base32()
    password = "my long local break glass test password"
    with sessions.begin() as db:
        admin = User(
            tenant_id=provider.tid,
            email="admin@example.test",
            password_hash=hash_password(password),
            totp_enabled=True,
            totp_secret=cipher().encrypt(secret.encode()).decode(),
        )
        db.add(admin)
        db.flush()
        uid = admin.id
    with (
        sessions() as db,
        pytest.raises(ManagementError),
        company_transaction(db, provider.tid, "operator") as scope,
    ):
        sso.set_policy(scope, uid)
    rid = role_for(sessions, uid, "admin")
    with sessions.begin() as db:
        # A second admin makes the existing last-admin safeguard insufficient.
        db.add(UserRole(tenant_id=provider.tid, user_id=provider.uid, role_id=rid))
    with sessions() as db, company_transaction(db, provider.tid, "operator") as scope:
        sso.set_policy(scope, uid)
    assert identity(browser, old) == 401
    assert browser.post("/auth/refresh", headers=csrf(browser)).status_code == 401
    assert browser.post("/auth/login", json=creds).status_code == 401
    for operation in (
        lambda scope: set_active(scope, uid, False),
        lambda scope: set_membership(scope, uid, rid, False),
        lambda scope: sso.set_link(scope, "google", uid, "emergency"),
    ):
        with (
            sessions() as db,
            pytest.raises(ManagementError),
            company_transaction(db, provider.tid, "operator") as scope,
        ):
            operation(scope)
    details = dict(company_slug="first", email=admin.email, password=password)
    assert browser.post("/auth/login", json=details).status_code == 401
    auth = login(browser, dict(details, code=pyotp.TOTP(secret).now()))
    assert (
        browser.post(
            "/auth/mfa/disable",
            headers=auth,
            json=dict(password=password, code="123456"),
        ).status_code
        == 403
    )
    provider.start()
    assert provider.callback() == "/sso/finish"
    assert provider.finish().status_code == 200
    with sessions() as db, company_transaction(db, provider.tid, "operator") as scope:
        sso.set_policy(scope, None)
    assert identity(browser, login(browser, creds)) == 200


def test_recheck_mfa_and_unlink_on_pending_sign_in(provider, sessions):
    secret = pyotp.random_base32()
    with sessions.begin() as db:
        user = db.get(User, provider.uid)
        user.totp_enabled = True
        user.totp_secret = cipher().encrypt(secret.encode()).decode()
    provider.start()
    assert provider.callback() == "/sso/finish"
    assert provider.finish().status_code == 401
    provider.start()
    assert provider.callback() == "/sso/finish"
    assert provider.finish(code=pyotp.TOTP(secret).now()).status_code == 200
    provider.start()
    assert provider.callback() == "/sso/finish"
    with sessions() as db, company_transaction(db, provider.tid, "operator") as scope:
        sso.set_link(scope, "google", provider.uid)
    assert provider.finish().status_code == 401
    with sessions() as db:
        assert not db.scalar(select(SSOIdentity.user_id).filter_by(provider="google"))
        assert db.scalars(select(LoginSession)).one().revoked


def test_suspension_and_configuration_changes_in_flight(provider, sessions):
    provider.start()
    with sessions() as db, company_transaction(db, provider.tid, "operator") as scope:
        sso.configure(scope, "google", "example.test", "application", "rotated")
    assert provider.callback() == "/sso/error"
    assert not provider.calls
    provider.start("microsoft")
    assert provider.callback() == "/sso/finish"
    with sessions.begin() as db:
        db.get(Tenant, provider.tid).is_active = False
    assert provider.finish().status_code == 401
    assert (
        provider.browser.post(
            "/auth/sso/start", json=dict(company_slug="first", provider="google")
        ).status_code
        == 401
    )


def test_no_bootstrap_or_expired_invites(provider, sessions):
    from datetime import timedelta

    from app.db.models import Invitation
    from app.services.auth_sessions import now

    for bootstrap in [True, False]:
        with (
            sessions() as db,
            company_transaction(db, provider.tid, "operator") as scope,
        ):
            token = issue_invite(scope, "new@example.test", first_admin=bootstrap)
            if not bootstrap:
                db.scalars(select(Invitation)).one().expires_at = now() - timedelta(
                    seconds=1
                )
        provider.changes = dict(sub="new", email="new@example.test")
        provider.start(invitation=token)
        assert provider.callback() == "/sso/finish"
        assert provider.finish().status_code == 401
    with sessions() as db:
        assert not db.scalar(select(User.id).filter_by(email="new@example.test"))


def test_cross_origin_and_repeated_callback_parameters(provider, browser):
    assert (
        browser.post(
            "/auth/sso/start",
            headers={"Origin": "https://other.test"},
            json={"company_slug": "first", "provider": "google"},
        ).status_code
        == 403
    )
    state = provider.start()
    result = browser.get(
        "/auth/sso/callback",
        params={"state": [state, state], "code": "secret"},
        follow_redirects=False,
    )
    assert result.headers["location"] == "/sso/error"
    assert not provider.calls
