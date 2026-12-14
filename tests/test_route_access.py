"""Every HTTP method/path has an executed access probe, including hidden routes."""

from secrets import token_urlsafe
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.routes.demo import router as demo_router
from app.db.models import Feedback, User
from app.main import app
from tests.test_management import mail as mail
from tests.test_rag_and_audit import role_for
from tests.test_retrieval import actor, fresh_bearer, upload
from tests.test_retrieval import authorized as authorized

# Expected anonymous and disabled status for all these routes is 401.
# The number is the status for a signed admin of a DIFFERENT company.
PROTECTED = {
    "GET /auth/me": (None, 200),
    "POST /auth/password/change": (
        {"current_password": "invalid", "new_password": token_urlsafe(32)},
        401,
    ),
    "POST /auth/mfa/disable": ({"password": "invalid", "code": "123456"}, 401),
    "GET /audit/documents/{document_id}": (None, 404),
    "GET /audit/documents/{document_id}/export.csv": (None, 404),
    "POST /rag/query": ({"query": "budget"}, 200),
    "POST /retrieval/search": ({"query": "budget"}, 200),
    "GET /documents": (None, 200),
    "GET /documents/{document_id}": (None, 404),
    "DELETE /documents/{document_id}": (None, 404),
    "PATCH /documents/{document_id}": ({"name": "edited"}, 404),
    "POST /documents/browse": ({}, 200),
    "POST /documents/{document_id}/recipients": ({"kind": "users"}, 404),
    "POST /documents/{document_id}/impact": ({"kind": "delete", "value": ""}, 404),
    "GET /documents/{document_id}/status": (None, 404),
    "GET /admin/documents": (None, 200),
    "GET /documents/{document_id}/grants": (None, 404),
    "PUT /documents/{document_id}/grants/{kind}/{recipient_id}": ({}, 404),
    "DELETE /documents/{document_id}/grants/{kind}/{recipient_id}": ({}, 404),
    "PATCH /documents/{document_id}/classification": (
        {"classification": "public"},
        404,
    ),
    "POST /admin/documents/{document_id}/approvals/{approval_id}/approve": ({}, 404),
    "GET /admin/users": (None, 200),
    "POST /admin/invitations": ({"email": "invite@sample.test"}, 204),
    "PATCH /admin/users/{uid}": ({"is_active": False}, 404),
    "GET /admin/roles": (None, 200),
    "POST /admin/roles": ({"name": "reader"}, 201),
    "PATCH /admin/roles/{rid}": ({"name": "other"}, 404),
    "DELETE /admin/roles/{rid}": (None, 404),
    "GET /admin/roles/{rid}": (None, 404),
    "PUT /admin/users/{uid}/roles/{rid}": (None, 404),
    "DELETE /admin/users/{uid}/roles/{rid}": (None, 404),
    "GET /admin/usage": (None, 200),
    "GET /admin/ai": (None, 200),
    "PUT /admin/ai": ({"allow_external_ai": True}, 204),
    "GET /admin/overview": (None, 200),
    "GET /admin/activity": (None, 200),
    "GET /admin/security": (None, 200),
    "PATCH /admin/security": ({"require_admin_mfa": False}, 204),
    "GET /admin/feedback": (None, 200),
    "PATCH /admin/feedback/{feedback_id}": ({"status": "reviewed"}, 404),
    "POST /feedback": ({"kind": "product", "comment": "okay"}, 204),
    "POST /documents": ({"name": "local"}, 201),
    "POST /documents/upload": (None, 202),
    "POST /auth/logout-everywhere": (None, 204),
}
BAD = dict(
    company_slug="missing", email="someone@sample.test", password=token_urlsafe(30)
)
PUBLIC = {
    "GET /health": (None, 200),
    "GET /docs": (None, 200),
    "GET /docs/oauth2-redirect": (None, 200),
    "GET /openapi.json": (None, 200),
    "GET /redoc": (None, 200),
    "GET /auth/password-reset": (None, 200),
    "POST /auth/login": (BAD, 401),
    "POST /auth/refresh": (None, 401),
    "POST /auth/logout": (None, 401),
    "POST /auth/mfa/setup": (BAD, 401),
    "POST /auth/mfa/confirm": (dict(BAD, code="123456"), 401),
    "POST /auth/password-reset/request": (
        dict(company_slug="missing", email=BAD["email"]),
        202,
    ),
    "POST /auth/password-reset/confirm": (
        dict(token="invalid", new_password=BAD["password"]),
        400,
    ),
    "POST /auth/invitations/accept": (
        dict(token="invalid", password=BAD["password"]),
        400,
    ),
    "POST /auth/sso/start": (dict(company_slug="missing", provider="google"), 401),
    "POST /auth/sso/finish": ({}, 401),
    "GET /auth/sso/callback": (None, 303),
    "POST /auth/demo/login": ({"preset": "unknown"}, 401),
}


def routes(items):
    for item in items:
        if hasattr(item, "effective_candidates"):
            yield from routes(item.effective_candidates())
        else:
            assert item.methods, "Register access coverage for new mounts/transports"
            for method in item.methods:
                yield method + " " + item.path


def test_all_routes_have_access_tests():
    actual = list(routes(app.routes))
    if "POST /auth/demo/login" not in actual:
        actual.extend(routes(demo_router.routes))
    implicit = {
        "HEAD " + path
        for path in ("/docs", "/docs/oauth2-redirect", "/openapi.json", "/redoc")
    }
    assert len(actual) == len(set(actual))
    assert set(actual) == PROTECTED.keys() | PUBLIC.keys() | implicit


def test_public_routes_and_invalid_capabilities(client, credentials, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "demo_mode", True)
    demo = FastAPI()
    demo.dependency_overrides.update(app.dependency_overrides)
    demo.include_router(demo_router)
    with TestClient(demo) as demo_client:
        for key, (body, status) in PUBLIC.items():
            method, path = key.split()
            api = demo_client if path == "/auth/demo/login" else client
            res = api.request(method, path, json=body, follow_redirects=False)
            assert res.status_code == status, key
            assert credentials["tenant_id"] not in res.text
            assert credentials["email"] not in res.text
            if path == "/auth/sso/callback":
                assert res.headers["location"] == "/sso/error"
            if path.startswith("/docs") or path in ("/openapi.json", "/redoc"):
                assert client.head(path).content == b""


def test_bearer_matrix(authorized, credentials, sessions, mail):
    client = authorized
    uid = client.get("/auth/me").json()["user_id"]
    marker = "confidential-" + uuid4().hex
    doc = upload(client, marker)
    role = role_for(sessions, uid, "owner")
    assert (
        client.post("/feedback", json=dict(kind="bug", comment=marker)).status_code
        == 204
    )
    with sessions() as db:
        feedback = db.scalars(select(Feedback.id)).one()
    foreign, reader = actor(sessions)
    role_for(sessions, foreign, "admin")
    admin = fresh_bearer(sessions, foreign)
    disabled = client.headers.pop("Authorization")
    client.cookies.clear()
    with sessions.begin() as db:
        db.get(User, uid).is_active = False
    tid = credentials["tenant_id"]
    for key, (body, expected) in PROTECTED.items():
        method, pattern = key.split()
        path = pattern.format(
            uid=uid,
            rid=role,
            document_id=doc,
            feedback_id=feedback,
            kind="users",
            recipient_id=uid,
            approval_id=uuid4(),
        )

        def probe(token, status):
            headers = {"X-Tenant-ID": tid, "X-Role": "admin"}
            if token:
                headers["Authorization"] = token
            options = {"json": body}
            if path == "/documents/upload":
                headers.update(
                    {"X-Filename": "upload.txt", "Content-Type": "text/plain"}
                )
                options = {"content": b"ordinary data"}
            res = client.request(
                method,
                path,
                headers=headers,
                params={"tenant_id": tid, "user_id": uid, "roles": "admin"},
                **options,
            )
            assert res.status_code == status, (key, status, res.status_code)
            for private in (
                tid,
                uid,
                role,
                doc,
                feedback,
                credentials["email"],
                marker,
            ):
                assert private not in res.text and private not in str(res.headers), key

        probe(None, 401)
        probe(disabled, 401)
        if path.startswith(("/audit/", "/admin/")):
            probe(reader, 403)
        probe(admin, expected)
    with sessions() as db:
        assert db.get(Feedback, feedback).status == "new"
