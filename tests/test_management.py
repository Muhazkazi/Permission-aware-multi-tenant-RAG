"""Company administration with signed requests, real SQL and captured local mail."""

import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from threading import Barrier
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import DBAPIError

from app.core.principal import AuthenticatedPrincipal
from app.db.base import Base
from app.db.models import AdminAuditLog, Invitation, Role, Tenant, User, UserRole
from app.db.session import create_session_factory
from app.integrations.mail import get_mailer
from app.main import app
from app.services import management
from app.services.auth_sessions import new_family
from app.services.document_acl import AclSyncPending, change_read_grant
from scripts import company
from tests.test_rag_and_audit import role_for
from tests.test_retrieval import actor, fresh_bearer, search, upload
from tests.test_retrieval import authorized as authorized


@pytest.fixture
def mail(monkeypatch):
    outbox = Mock()
    monkeypatch.setitem(app.dependency_overrides, get_mailer, lambda: outbox)
    return outbox


@pytest.fixture
def admin(authorized, sessions):
    uid = authorized.get("/auth/me").json()["user_id"]
    rid = role_for(sessions, uid, "admin")
    assert authorized.get("/admin/users").status_code == 403
    authorized.headers["Authorization"] = fresh_bearer(sessions, uid)
    return uid, rid


# Exercise every administrative route through the real authentication dependency.
ROUTES = [
    ("GET", "/admin/users", None),
    ("GET", "/admin/roles", None),
    ("POST", "/admin/invitations", {"email": "join@example.test"}),
    ("PATCH", "/admin/users/{uid}", {"is_active": False}),
    ("POST", "/admin/roles", {"name": "finance"}),
    ("PATCH", "/admin/roles/{rid}", {"name": "finance"}),
    ("DELETE", "/admin/roles/{rid}", None),
    ("PUT", "/admin/users/{uid}/roles/{rid}", None),
    ("DELETE", "/admin/users/{uid}/roles/{rid}", None),
]


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_admin_route_authority(method, path, body, authorized, sessions, admin, mail):
    uid, rid = admin
    client = authorized
    token = client.headers.pop("Authorization")
    url = path.format(uid=uid, rid=rid)

    def request(payload=body):
        return client.request(method, url, json=payload)

    assert request().status_code == 401
    with sessions() as db:
        home_tenant = db.get(User, uid).tenant_id
    _, staff_token = actor(sessions, home_tenant)
    client.headers["Authorization"] = staff_token
    assert request().status_code == 403
    other_uid, other_token = actor(sessions)
    client.headers["Authorization"] = other_token
    assert request().status_code == 403
    other_rid = role_for(sessions, other_uid, "admin")
    client.headers["Authorization"] = fresh_bearer(sessions, other_uid)
    if "{" in path:
        assert request().status_code == 404
    elif method == "GET":
        records = request().json()
        assert [r["id"] for r in records] == [
            other_uid if path.endswith("users") else other_rid
        ]
    else:
        with sessions() as db:
            tid = db.get(User, uid).tenant_id
            other_tid = db.get(User, other_uid).tenant_id
        assert request(dict(body, tenant_id=tid)).status_code == 422
        assert request().status_code in (201, 204)
        with sessions() as db:
            target = Role if path.endswith("roles") else Invitation
            predicate = (
                target.name == "finance"
                if target is Role
                else target.email == body["email"]
            )
            assert db.scalars(select(target.tenant_id).where(predicate)).all() == [
                other_tid
            ]
    client.headers["Authorization"] = token
    with sessions.begin() as db:
        db.get(User, uid).is_active = False
    assert request().status_code == 401


def test_operator_bootstrap_and_suspension(client, sessions, mail, monkeypatch, capsys):
    monkeypatch.setattr(company, "get_session_factory", lambda: sessions)
    monkeypatch.setattr(company, "get_mailer", lambda: mail)

    def cli(*args):
        monkeypatch.setattr(sys, "argv", ["company", *args])
        company.main()

    cli("create", "--slug", "orchard", "--name", "Orchard")
    tid = capsys.readouterr().out.strip()
    with pytest.raises(SystemExit):
        cli("create", "--slug", "orchard", "--name", "Other")
    email = "first@example.test"
    cli("invite-admin", "--tenant", tid, "--email", email)
    address, slug, token = mail.send.call_args.args
    assert (address, slug) == (email, "orchard")
    payload = {"token": token, "password": token_urlsafe(24)}
    cli("suspend", "--tenant", tid)
    assert client.post("/auth/invitations/accept", json=payload).status_code == 400
    cli("reactivate", "--tenant", tid)
    accepted = client.post("/auth/invitations/accept", json=payload)
    assert accepted.status_code == 201 and accepted.json() == {"tenant_id": tid}
    assert client.post("/auth/invitations/accept", json=payload).status_code == 400
    with pytest.raises(SystemExit):
        cli("invite-admin", "--tenant", tid, "--email", "later@example.test")
    creds = {"company_slug": "orchard", "email": email, "password": payload["password"]}
    bearer = client.post("/auth/login", json=creds).json()["access_token"]
    client.headers["Authorization"] = "Bearer " + bearer
    assert client.get("/auth/me").json()["roles"] == ["admin"]
    cli("suspend", "--tenant", tid)
    assert client.get("/auth/me").status_code == 401
    assert client.get("/admin/users").status_code == 401
    assert client.post("/retrieval/search", json={"query": "test"}).status_code == 401
    assert client.post("/auth/login", json=creds).status_code == 401
    cli("reactivate", "--tenant", tid)
    assert client.post("/auth/login", json=creds).status_code == 200
    with sessions() as db:
        actions = {r.action for r in db.scalars(select(AdminAuditLog))}
        assert {
            "company.create",
            "company.suspend",
            "company.reactivate",
            "invitation.first_admin",
            "invitation.accept",
            "membership.assign",
        } <= actions


def test_invite_rotation_expiry_binding_and_audit(authorized, sessions, admin, mail):
    client = authorized
    path = "/admin/invitations"
    request = {"email": "new@example.test"}
    assert client.post(path, json=dict(request, first_admin=True)).status_code == 422
    mail.send.side_effect = OSError("relay unavailable")
    assert client.post(path, json=request).status_code == 503
    old = mail.send.call_args.args[-1]
    mail.send.side_effect = None
    assert client.post(path, json=request).status_code == 204
    secret = mail.send.call_args.args[-1]
    data = {"password": token_urlsafe(24), "token": secret}
    accept = "/auth/invitations/accept"
    # The capability alone authorizes acceptance. Clients cannot change its scope.
    client.headers.pop("Authorization")
    assert client.post(accept, json=dict(data, token=old)).status_code == 400
    assert (
        client.post(
            accept, json=dict(data, email="other@example.test", roles=["admin"])
        ).status_code
        == 422
    )
    with sessions.begin() as db:
        invite = db.scalars(select(Invitation)).one()
        assert invite.token_hash == sha256(secret.encode()).hexdigest()
        invite.expires_at = datetime.now() - timedelta(days=1)
    assert client.post(accept, json=data).status_code == 400
    with sessions() as db:
        assert db.scalar(select(User).where(User.email == request["email"])) is None
        for row in db.scalars(select(AdminAuditLog)):
            assert secret not in str(vars(row))
            assert row.actor == admin[0] and row.created_at and row.target
    for statement in (
        "UPDATE admin_audit_logs SET action='other'",
        "DELETE FROM admin_audit_logs",
    ):
        with pytest.raises(DBAPIError, match="append-only"), sessions.begin() as db:
            db.execute(text(statement))


def test_invitation_authority_is_bound_to_recipient(authorized, sessions, admin, mail):
    client = authorized
    tenant = client.get("/auth/me").json()["tenant_id"]
    email = "invited@example.test"
    assert client.post("/admin/invitations", json={"email": email}).status_code == 204
    payload = {"token": mail.send.call_args.args[-1], "password": token_urlsafe(24)}
    accept = "/auth/invitations/accept"
    other_uid, bearer = actor(sessions)
    role_for(sessions, other_uid, "admin")
    client.headers["Authorization"] = bearer
    with sessions() as db:
        other_tenant = db.get(User, other_uid).tenant_id
    assert (
        client.post(accept, json=dict(payload, tenant_id=other_tenant)).status_code
        == 422
    )
    assert client.post(accept, json=dict(payload, token="invalid")).status_code == 400
    with sessions.begin() as db:
        db.get(User, other_uid).is_active = False
    assert (
        client.post(accept, json={"password": payload["password"]}).status_code == 422
    )
    client.headers.pop("Authorization")
    assert client.post(accept, json=payload).json() == {"tenant_id": tenant}
    with sessions() as db:
        user = db.scalars(select(User).where(User.email == email)).one()
        assert user.tenant_id == tenant and not user.user_roles
        assert not db.get(User, other_uid).is_active


def test_member_lifecycle_and_role_policy(authorized, sessions, admin, mail):
    client = authorized
    uid, reserved = admin
    token = client.headers["Authorization"]
    email = "staff@example.test"
    assert client.post("/admin/invitations", json={"email": email}).status_code == 204
    password = token_urlsafe(24)
    accept = client.post(
        "/auth/invitations/accept",
        json={"token": mail.send.call_args.args[-1], "password": password},
    )
    assert accept.status_code == 201
    creds = {
        "company_slug": "first",
        "email": email,
        "password": password,
    }
    member = "Bearer " + client.post("/auth/login", json=creds).json()["access_token"]
    users = client.get("/admin/users").json()
    staff = next(u for u in users if u["email"] == email)
    assert staff["role_ids"] == []
    assert client.get("/admin/users?limit=1&offset=1").json() == users[1:]
    assert client.get("/admin/users?limit=0").status_code == 422
    for name in ("admin", "Admin"):
        assert client.post("/admin/roles", json={"name": name}).status_code in (
            409,
            422,
        )
    assert client.delete(f"/admin/roles/{reserved}").status_code == 409
    assert (
        client.patch(f"/admin/roles/{reserved}", json={"name": "ops"}).status_code
        == 409
    )
    assert client.delete(f"/admin/users/{uid}/roles/{reserved}").status_code == 409
    assert (
        client.patch(f"/admin/users/{uid}", json={"is_active": False}).status_code
        == 409
    )
    rid = client.post("/admin/roles", json={"name": "ops"}).json()["id"]
    assert (
        client.patch(f"/admin/roles/{rid}", json={"name": "admin"}).status_code == 409
    )
    assert (
        client.patch(f"/admin/roles/{rid}", json={"name": "ops2"}).json()["name"]
        == "ops2"
    )
    assert client.put(f"/admin/users/{uid}/roles/{rid}").status_code == 403
    assert len(client.get("/admin/roles?limit=1&offset=1").json()) == 1
    foreign_uid, _ = actor(sessions)
    foreign_role = role_for(sessions, foreign_uid, "outside")
    member_path = f"/admin/users/{staff['id']}"
    for verb in (client.put, client.delete):
        assert verb(member_path + "/roles/" + foreign_role).status_code == 404
        assert verb(f"/admin/users/{foreign_uid}/roles/{rid}").status_code == 404
    for active in (False, True):
        assert client.patch(member_path, json={"is_active": active}).status_code == 204
        client.headers["Authorization"] = member
        assert client.get("/auth/me").status_code == 401
        assert client.post("/auth/login", json=creds).status_code == (
            200 if active else 401
        )
        client.headers["Authorization"] = token


def test_role_revocation_and_stale_vector_cleanup(
    authorized, sessions, admin, vector_store, monkeypatch
):
    client = authorized
    tid = client.get("/auth/me").json()["tenant_id"]
    doc = upload(client)
    owner = client.headers["Authorization"]
    member_id, bearer = actor(sessions, tid)
    rid = client.post("/admin/roles", json={"name": "reader"}).json()["id"]
    membership = f"/admin/users/{member_id}/roles/{rid}"
    assert client.put(membership).status_code == 204
    delete_path = f"/admin/roles/{rid}"
    assert client.delete(delete_path).status_code == 409

    def change(grant):
        with sessions() as db:
            change_read_grant(
                db,
                vector_store,
                tenant_id=tid,
                document_id=doc,
                role_id=rid,
                grant=grant,
            )

    change(True)
    client.headers["Authorization"] = bearer
    assert search(client) == []
    bearer = fresh_bearer(sessions, member_id)
    client.headers["Authorization"] = bearer
    assert [hit["document_id"] for hit in search(client)] == [doc]
    client.headers["Authorization"] = owner
    assert client.delete(membership).status_code == 204
    client.headers["Authorization"] = bearer
    assert search(client) == []
    assert (
        client.post("/rag/query", json={"query": "search phrase"}).json()["citations"]
        == []
    )
    client.headers["Authorization"] = owner
    assert (
        client.delete(delete_path).status_code == 409
    )  # still granted on the document
    with monkeypatch.context() as patch:
        patch.setattr(vector_store, "sync_document_acl", Mock(side_effect=RuntimeError))
        with pytest.raises(AclSyncPending):
            change(False)
        assert client.delete(delete_path).status_code == 503
    assert vector_store.documents_with_role(tid, rid) == {doc}
    assert client.delete(delete_path).status_code == 204
    assert vector_store.documents_with_role(tid, rid) == set()
    with sessions() as db:
        assert db.get(Role, rid) is None
        assert db.get(User, member_id) is not None


def exercise_last_admin_race(sessions):
    """Two actual connections enter with an earlier principal snapshot each."""
    with sessions.begin() as db:
        tenant = Tenant(name=str(uuid4()))
        role = Role(tenant=tenant, name="admin")
        users = [
            User(tenant=tenant, email=f"{i}@example.test", password_hash="unused")
            for i in range(2)
        ]
        db.add_all([UserRole(user=u, role=role) for u in users])
        db.flush()
        tid, rid = tenant.id, role.id
        ids = [u.id for u in users]
        session_ids = [new_family(db, u, verified=False)[0].id for u in users]
    ready = Barrier(2)

    def remove(i):
        with sessions() as db:
            p = AuthenticatedPrincipal(
                db.get(User, ids[i]),
                db.get(Tenant, tid),
                (db.get(Role, rid),),
                session_ids[i],
            )
            ready.wait(timeout=15)
            try:
                with management.admin_transaction(db, p) as scope:
                    if i:
                        management.set_active(scope, ids[i], False)
                    else:
                        management.set_membership(scope, ids[i], rid, False)
            except management.ManagementError as e:
                return e.status
            return 204

    with ThreadPoolExecutor(2) as workers:
        assert sorted(workers.map(remove, range(2))) == [204, 409]
    with sessions() as db:
        remaining = (
            select(func.count())
            .select_from(UserRole)
            .join(UserRole.user)
            .where(
                UserRole.tenant_id == tid,
                UserRole.role_id == rid,
                User.is_active.is_(True),
            )
        )
        assert db.scalar(remaining) == 1
        survivor = db.scalars(
            select(User.id)
            .join(User.user_roles)
            .where(
                UserRole.tenant_id == tid,
                UserRole.role_id == rid,
                User.is_active.is_(True),
            )
        ).one()
        # The default MySQL collation also resolves upper-case path IDs.
        # Both removal paths must still recognize the surviving admin.
        using_mysql = db.get_bind().dialect.name == "mysql"
        target = survivor.upper() if using_mysql else survivor
        for operation in ("deactivate", "remove"):
            with pytest.raises(management.ManagementError) as error:
                with management.company_transaction(db, tid, survivor) as scope:
                    if operation == "deactivate":
                        management.set_active(scope, target, False)
                    else:
                        management.set_membership(scope, target, rid, False)
            assert error.value.status == 409


def test_last_admin_concurrent_changes(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'management.db'}")
    try:
        Base.metadata.create_all(engine)
        exercise_last_admin_race(create_session_factory(engine))
    finally:
        engine.dispose()


def test_audit_failure_rolls_back_management(authorized, sessions, admin):
    with sessions.begin() as db:
        db.execute(
            text(
                "CREATE TRIGGER fail_audit BEFORE INSERT ON admin_audit_logs "
                "BEGIN SELECT RAISE(ABORT,'audit failure'); END"
            )
        )
    response = authorized.post("/admin/roles", json={"name": "finance"})
    assert response.status_code >= 400
    with sessions() as db:
        assert db.scalar(select(Role).where(Role.name == "finance")) is None
