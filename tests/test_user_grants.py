"""Signed requests, durable user grants, and tenant isolation at both ACL layers."""

import sys

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, NoResultFound

from app.db.models import DocumentUserPermission, User
from app.services.document_acl import AclSyncPending, change_read_grant
from app.services.vector_store import document_filter
from scripts import change_read_grant as grant_cli
from tests.test_classification import answer, search, upload
from tests.test_classification import offline as offline
from tests.test_retrieval import actor
from tests.test_retrieval import authorized as authorized


def test_retry_failed_grant_sync_for_roleless_internal_owner(
    authorized, sessions, credentials, vector_store, monkeypatch
):
    tenant = credentials["tenant_id"]
    owner = authorized.get("/auth/me").json()["user_id"]
    doc = upload(authorized, "internal", "The archive code is blue.").json()[
        "document_id"
    ]
    selector = document_filter(tenant, doc)
    # Version-one internal points listed the owner without giving them access.
    vector_store.client.delete_payload(
        vector_store.collection, ["user_acl_version"], selector
    )
    vector_store.client.set_payload(
        vector_store.collection, {"allowed_users": [owner]}, selector
    )
    assert authorized.get(f"/documents/{doc}").status_code == 404
    assert search(authorized, "archive code") == set()
    with sessions() as session:

        def change(grant):
            change_read_grant(
                session,
                vector_store,
                tenant_id=tenant,
                document_id=doc,
                user_id=owner,
                grant=grant,
            )

        with monkeypatch.context() as m:

            def fail_sync(_):
                raise OSError("unavailable")

            m.setattr(vector_store, "sync_document_acl", fail_sync)
            with pytest.raises(AclSyncPending):
                change(True)
        with sessions() as check:
            assert check.scalar(select(DocumentUserPermission.user_id)) == owner
        change(True)
        assert search(authorized, "archive code") == {doc}
        change(False)
        assert search(authorized, "archive code") == set()
        assert answer(authorized, "archive code")["citations"] == []


@pytest.mark.parametrize("level", ["confidential", "internal"])
@pytest.mark.parametrize("sync_outage", [False, True])
def test_direct_grant_then_revoke_same_jwt(
    authorized, sessions, credentials, vector_store, monkeypatch, level, sync_outage
):
    owner = authorized.get("/auth/me").json()["user_id"]
    tenant = credentials["tenant_id"]
    target = upload(authorized, level, "The archive code is blue. " * 100).json()[
        "document_id"
    ]
    anchor = upload(authorized, "public", "Public minutes.").json()["document_id"]
    uid, authorized.headers["Authorization"] = actor(sessions, tenant)

    def change(grant):
        with sessions() as session:
            change_read_grant(
                session,
                vector_store,
                tenant_id=tenant,
                document_id=target,
                user_id=uid,
                grant=grant,
            )

    def assert_snapshot(granted):
        points, _ = vector_store.client.scroll(vector_store.collection)
        readers = {owner} if level == "confidential" else set()
        if granted:
            readers.add(uid)
        target_points = [p for p in points if p.payload["document_id"] == target]
        assert len(target_points) > 1
        assert all(set(p.payload["allowed_users"]) == readers for p in target_points)

    assert search(authorized, "archive code") == {anchor}
    change(True)
    change(True)
    assert_snapshot(True)
    assert search(authorized, "archive code") == {anchor, target}
    assert {
        c["document_id"] for c in answer(authorized, "archive code")["citations"]
    } == {target}

    if sync_outage:

        def fail_sync(_):
            raise OSError("vector store unavailable")

        with monkeypatch.context() as m:
            m.setattr(vector_store, "sync_document_acl", fail_sync)
            with pytest.raises(AclSyncPending):
                change(False)
        assert_snapshot(True)
    else:
        change(False)
        assert_snapshot(False)
    # First protected request after revoke; a public hit keeps Qdrant in the path.
    assert search(authorized, "archive code") == {anchor}
    assert answer(authorized, "archive code")["citations"] == []
    assert authorized.get(f"/documents/{target}").status_code == 404
    change(False)
    assert_snapshot(False)


def test_cross_tenant_direct_grants_fail_in_service_and_database(
    authorized, credentials, vector_store, sessions
):
    target = upload(authorized, "confidential", "Private text.").json()["document_id"]
    uid, _ = actor(sessions)
    with sessions() as session:
        foreign_tenant = session.get_one(User, uid).tenant_id
    for tenant in (credentials["tenant_id"], foreign_tenant):
        scope = dict(tenant_id=tenant, document_id=target, user_id=uid)
        with sessions() as session, pytest.raises(NoResultFound):
            change_read_grant(session, vector_store, **scope, grant=True)
        with pytest.raises(IntegrityError), sessions.begin() as session:
            session.add(DocumentUserPermission(**scope))
            session.flush()
    with sessions() as session:
        assert (
            session.scalar(select(func.count()).select_from(DocumentUserPermission))
            == 0
        )
    points, _ = vector_store.client.scroll(vector_store.collection)
    assert all(uid not in p.payload["allowed_users"] for p in points)


@pytest.mark.parametrize("recipients", [{}, {"user_id": "user", "role_id": "role"}])
def test_grant_requires_exactly_one_recipient(
    sessions, vector_store, monkeypatch, recipients
):
    with sessions() as session, pytest.raises(ValueError, match="exactly one"):
        change_read_grant(
            session,
            vector_store,
            tenant_id="tenant",
            document_id="doc",
            grant=True,
            **recipients,
        )
    args = ["grant", "--tenant", "tenant", "--document", "doc"]
    if recipients:
        args.extend(["--user", "user", "--role", "role"])
    monkeypatch.setattr(sys, "argv", ["change_read_grant", *args])
    with pytest.raises(SystemExit) as exc:
        grant_cli.main()
    assert exc.value.code == 2
