"""Phase 6 uses actual bearer validation, tenant SQL and HTTP response bodies."""

import csv
from datetime import datetime
from io import StringIO
from types import SimpleNamespace

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError

from app.api.routes.audit import spreadsheet_cell
from app.db.base import Base
from app.db.models import (
    AdminAuditLog,
    DocumentPermission,
    RetrievalAuditLog,
    SecurityAlert,
    Tenant,
    User,
    UserRole,
)
from tests.test_management import admin as admin
from tests.test_rag_and_audit import role_for
from tests.test_retrieval import actor, fresh_bearer, search, upload
from tests.test_retrieval import authorized as authorized


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/admin/overview"),
        ("GET", "/admin/usage"),
        ("GET", "/admin/security"),
        ("PATCH", "/admin/security"),
        ("GET", "/admin/activity"),
        ("GET", "/admin/roles/{role}"),
        ("GET", "/audit/documents/{doc}"),
        ("GET", "/audit/documents/{doc}/export.csv"),
    ],
)
def test_report_authorization(method, path, authorized, admin, sessions, credentials):
    uid, rid = admin
    client = authorized
    tid = credentials["tenant_id"]
    url = path.format(role=rid, doc=upload(client))
    token = client.headers.pop("Authorization")

    def call():
        return client.request(
            method,
            url + "?tenant_id=" + tid + "&roles=admin",
            headers={"X-Role": "admin"},
            json={"require_admin_mfa": True} if method == "PATCH" else None,
        )

    assert call().status_code == 401
    _, client.headers["Authorization"] = actor(sessions, tid)
    assert call().status_code == 403
    other, client.headers["Authorization"] = actor(sessions)
    role_for(sessions, other, "admin")
    assert call().status_code == 403
    client.headers["Authorization"] = fresh_bearer(sessions, other)
    result = call()
    if "{" in path:
        assert result.status_code == 404
    elif method == "PATCH":
        assert result.status_code == 204
        with sessions() as db:
            assert not db.get(Tenant, tid).require_admin_mfa
    else:
        assert result.status_code == 200
        assert uid not in result.text and tid not in result.text
        if path.endswith("overview") or path.endswith("usage"):
            assert result.json()["documents"] == 0
        else:
            assert result.json()["items"] == []
    client.headers["Authorization"] = token
    with sessions.begin() as db:
        db.get(User, uid).is_active = False
    assert call().status_code == 401
    with sessions.begin() as db:
        db.get(User, uid).is_active = True
        db.delete(db.get(UserRole, (tid, uid, rid)))
    assert call().status_code == 403


def test_alert_migration_preserves_history():
    revisions = ScriptDirectory.from_config(Config("alembic.ini"))
    migration = revisions.get_revision("20261213_0011")
    assert migration.down_revision == "20261212_0010"
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            migration.module.upgrade()
            table = Base.metadata.tables["security_alerts"]
            connection.execute(
                table.insert().values(
                    id="a",
                    tenant_id="t",
                    user_id="u",
                    request_id="r",
                    reason="access_denied",
                    point_id="p",
                )
            )
            for statement in [
                "DELETE FROM security_alerts",
                "UPDATE security_alerts SET reason='changed'",
                "REPLACE INTO security_alerts SELECT * FROM security_alerts",
            ]:
                with pytest.raises(DBAPIError, match="append-only"):
                    connection.exec_driver_sql(statement)
            with pytest.raises(RuntimeError, match="preserved"):
                migration.module.downgrade()


def test_role_members_grants_and_people(authorized, admin, sessions, credentials):
    client = authorized
    uid, rid = admin
    doc = upload(client)
    with sessions.begin() as db:
        db.add(
            DocumentPermission(
                tenant_id=credentials["tenant_id"], document_id=doc, role_id=rid
            )
        )
    assert client.get("/admin/users?search=READ").json()[0]["id"] == uid
    assert client.get("/admin/users?search=%25").json() == []
    assert client.get("/admin/roles").json() == [
        {"id": rid, "name": "admin", "members": 1, "grants": 1}
    ]
    assert client.get("/admin/roles/" + rid).json() == {
        "members": [credentials["email"]],
        "grants": [{"document_id": doc, "name": "notes.txt"}],
    }


def test_security_alerts_overview_and_policy(
    authorized, admin, sessions, vector_store, monkeypatch, credentials
):
    client = authorized
    upload(client)
    monkeypatch.setattr(
        vector_store, "search", lambda *args: [SimpleNamespace(id="untrusted", score=1)]
    )
    assert not search(client)
    login = {
        "company_slug": "first",
        "email": credentials["email"],
        "password": "incorrect",
    }
    assert client.post("/auth/login", json=login).status_code == 401
    assert client.get("/admin/overview").json() == {
        "users": 1,
        "documents": 1,
        "queries": 1,
        "alerts": 2,
    }
    events = client.get("/admin/security?kind=drop").json()
    assert events["total"] == 1
    drop = events["items"][0]
    assert drop["reason"] == "unknown_or_outside_tenant"
    assert drop["person"] == credentials["email"]
    with sessions() as db:
        alert = db.scalars(select(SecurityAlert)).one()
        assert (
            alert.request_id
            == drop["request_id"]
            == db.scalar(select(RetrievalAuditLog.id))
        )
        assert alert.point_id.startswith("sha256:")
    for op in ("DELETE FROM security_alerts", "UPDATE security_alerts SET reason='x'"):
        with pytest.raises(DBAPIError, match="append-only"), sessions.begin() as db:
            db.execute(text(op))
    failed = client.get("/admin/security?kind=login").json()
    assert failed["total"] == 1 and failed["items"][0]["reason"] == "login.denied"
    assert (
        client.patch("/admin/security", json={"require_admin_mfa": True}).status_code
        == 204
    )
    assert client.get("/admin/overview").status_code == 401
    login["password"] = credentials["password"]
    assert client.post("/auth/login", json=login).status_code == 401
    with sessions() as db:
        assert db.get(Tenant, credentials["tenant_id"]).require_admin_mfa
        assert db.scalar(
            select(AdminAuditLog.id).where(
                AdminAuditLog.action == "company.admin_mfa.required"
            )
        )


@pytest.mark.parametrize(
    "value",
    ["=1+2", "+42", "-1", "@a", "  =x", "\tvalue", "\rvalue", "\nvalue", "\ufeff＝1"],
)
def test_spreadsheet_prefix(value):
    assert spreadsheet_cell(value) == "'" + value


def test_custom_range_and_audited_safe_csv(
    authorized, admin, sessions, credentials, monkeypatch
):
    # The fixed historical fixture must be inside the query visibility window.
    monkeypatch.setattr("app.api.routes.audit.now", lambda: datetime(2025, 1, 4))
    client = authorized
    uid, _ = admin
    doc = upload(client)
    query = ' =1,"x"\r\n=2'
    with sessions.begin() as db:
        for day in [1, 2, 3]:
            db.add(
                RetrievalAuditLog(
                    tenant_id=credentials["tenant_id"],
                    user_id=uid,
                    created_at=datetime(2025, 1, day, 23, 59, 59),
                    query_text=query if day == 2 else "outside",
                    query_hash="a" * 64,
                    outcome="success",
                    details_json={"documents": {doc: ["chunk"]}},
                )
            )
    path = "/audit/documents/" + doc
    for params in ("?start=2025-01-01", "?start=2025-01-03&end=2025-01-01"):
        assert client.get(path + params).status_code == 422
    dates = "?start=2025-01-02&end=2025-01-02"
    (row,) = client.get(path + dates).json()
    assert row["query_text"] == query and row["person"] == credentials["email"]
    response = client.get(path + "/export.csv" + dates)
    assert response.headers["cache-control"] == "no-store"
    assert "attachment" in response.headers["content-disposition"]
    (exported,) = csv.DictReader(StringIO(response.text, newline=""))
    assert exported["Query"] == "'" + query and exported["Person"] == row["person"]
    page = client.get(
        "/admin/activity?action=audit.document_export&days=7&limit=1"
    ).json()
    assert page["total"] == 1
    assert page["items"][0]["target"] == doc
    assert page["items"][0]["actor"] == credentials["email"]
    assert (
        client.get("/admin/activity?action=audit.document_export&offset=1").json()[
            "items"
        ]
        == []
    )
    with sessions.begin() as db:
        db.execute(
            text(
                "CREATE TRIGGER fail_export BEFORE INSERT ON admin_audit_logs "
                "BEGIN SELECT RAISE(ABORT,'no export'); END"
            )
        )
    denied = client.get(path + "/export.csv" + dates)
    assert denied.status_code >= 400 and "attachment" not in denied.headers
    assert query not in denied.text
