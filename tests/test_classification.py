"""Classification policy across signed HTTP requests, SQL and in-memory Qdrant."""

from unittest.mock import patch

import pytest
from qdrant_client import models
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, NoResultFound

from app.core.classification import Classification
from app.db.models import Document
from app.main import app
from app.services.document_acl import (
    AclSyncPending,
    change_classification,
    change_read_grant,
)
from app.services.llm import LocalProvider, get_provider
from app.services.vector_store import document_filter
from tests.test_rag_and_audit import role_for
from tests.test_retrieval import actor, fresh_bearer
from tests.test_retrieval import authorized as authorized


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_provider, LocalProvider)


def upload(client, level, content):
    headers = {"Content-Type": "text/plain", "X-Filename": "notes.txt"}
    if level is not None:
        headers["X-Classification"] = level
    response = client.post(
        "/documents/upload", headers=headers, content=content.encode()
    )
    if response.status_code == 202:
        assert response.json()["status"] == "queued"
        assert client.run_worker()
    return response


def search(client, query):
    response = client.post("/retrieval/search", json={"query": query, "top_k": 20})
    assert response.status_code == 200, response.text
    return {hit["document_id"] for hit in response.json()}


def answer(client, query):
    response = client.post("/rag/query", json={"query": query, "top_k": 20})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(
    ("persona", "visible"),
    [
        ("owner", {"public", "internal", "confidential"}),
        ("granted", {"public", "internal", "confidential"}),
        ("user-granted", {"public", "internal", "confidential"}),
        ("other-role", {"public", "internal"}),
        ("no-role", {"public"}),
        ("roleless-owner", {"public", "confidential"}),
        ("foreign", set()),
    ],
)
def test_classification_matrix(
    authorized, sessions, vector_store, credentials, persona, visible
):
    client = authorized
    tenant = credentials["tenant_id"]
    owner_token = client.headers["Authorization"]
    owner_id = client.get("/auth/me").json()["user_id"]
    documents = {}
    for level in Classification:
        response = upload(client, level, f"The {level} code is marker-{level}.")
        assert response.status_code == 202, response.text
        assert response.json()["classification"] == level
        documents[level] = response.json()["document_id"]

    foreign_user, foreign_token = actor(sessions)
    client.headers["Authorization"] = foreign_token
    role_for(sessions, foreign_user, "reader")
    client.headers["Authorization"] = fresh_bearer(sessions, foreign_user)
    # Give this tenant a candidate so even its denied reads exercise Qdrant.
    anchor = upload(client, "public", "Foreign meeting schedule.").json()["document_id"]

    if persona == "foreign":
        allowed_ids = {anchor}
    else:
        allowed_ids = {documents[level] for level in visible}
        if persona in {"owner", "roleless-owner"}:
            client.headers["Authorization"] = owner_token
            if persona == "owner":
                role_for(sessions, owner_id, "staff")
                client.headers["Authorization"] = fresh_bearer(sessions, owner_id)
        else:
            uid, client.headers["Authorization"] = actor(sessions, tenant)
            if persona == "user-granted":
                for doc_id in documents.values():
                    with sessions() as session:
                        change_read_grant(
                            session,
                            vector_store,
                            tenant_id=tenant,
                            document_id=doc_id,
                            user_id=uid,
                            grant=True,
                        )
            elif persona != "no-role":
                rid = role_for(sessions, uid, "reader")
                client.headers["Authorization"] = fresh_bearer(sessions, uid)
                if persona == "granted":
                    for doc_id in documents.values():
                        with sessions() as session:
                            change_read_grant(
                                session,
                                vector_store,
                                tenant_id=tenant,
                                document_id=doc_id,
                                role_id=rid,
                                grant=True,
                            )

    listing = client.get("/documents")
    assert listing.status_code == 200
    assert {d["document_id"] for d in listing.json()} == allowed_ids
    with patch.object(
        vector_store.client, "query_points", wraps=vector_store.client.query_points
    ) as call:
        assert search(client, "code") == allowed_ids
    scope = call.call_args.kwargs["query_filter"]
    mandatory = {condition.key: condition for condition in scope.must}
    assert (
        mandatory["tenant_id"].match.value == client.get("/auth/me").json()["tenant_id"]
    )
    assert set(mandatory["document_id"].match.any) == allowed_ids
    # Exercise the vector predicate independently: SQL's allowlist might hide
    # an overly broad Qdrant clause in a test of only the final HTTP response.
    records, _ = vector_store.client.scroll(
        vector_store.collection,
        scroll_filter=models.Filter(must=[mandatory["tenant_id"]], should=scope.should),
    )
    assert {point.payload["document_id"] for point in records} == allowed_ids
    for level, doc_id in documents.items():
        result = answer(client, f"What is the {level} code?")
        expected_ids = {doc_id} if level in visible else set()
        assert {c["document_id"] for c in result["citations"]} == expected_ids
        assert (f"marker-{level}" in result["answer"]) == (level in visible)


@pytest.mark.parametrize("sync_outage", [False, True])
def test_confidential_on_next_query_with_same_token(
    authorized, sessions, credentials, vector_store, monkeypatch, sync_outage
):
    client = authorized
    doc_id = upload(client, "public", "The archive code is blue. " * 100).json()[
        "document_id"
    ]
    anchor = upload(client, "public", "The lobby opens at noon.").json()["document_id"]
    _, client.headers["Authorization"] = actor(sessions, credentials["tenant_id"])
    assert search(client, "archive code") == {doc_id, anchor}
    assert answer(client, "archive code")["citations"]

    def restrict(tenant):
        with sessions() as session:
            change_classification(
                session,
                vector_store,
                tenant_id=tenant,
                document_id=doc_id,
                classification="confidential",
            )

    with pytest.raises(NoResultFound):
        restrict("another-tenant")
    if sync_outage:
        with monkeypatch.context() as m:

            def offline(_):
                raise OSError("Qdrant unavailable")

            m.setattr(vector_store, "sync_document_acl", offline)
            with pytest.raises(AclSyncPending):
                restrict(credentials["tenant_id"])
        points, _ = vector_store.client.scroll(vector_store.collection)
        assert all(p.payload["classification"] == "public" for p in points)
    else:
        restrict(credentials["tenant_id"])
    assert search(client, "archive code") == {anchor}
    assert answer(client, "archive code")["citations"] == []
    restrict(credentials["tenant_id"])  # also repairs an unacknowledged sync
    points, _ = vector_store.client.scroll(vector_store.collection)
    target = [p for p in points if p.payload["document_id"] == doc_id]
    assert len(target) > 1 and all(
        p.payload["classification"] == "confidential" for p in target
    )
    assert [
        p.payload["classification"]
        for p in points
        if p.payload["document_id"] == anchor
    ] == ["public"]


def test_classification_inputs_and_database_constraint(authorized, sessions):
    for level in Classification:
        resp = authorized.post(
            "/documents", json={"name": "Policy", "classification": level}
        )
        assert resp.status_code == 201
        assert resp.json()["classification"] == level
    resp = authorized.post("/documents", json={"name": "Private"})
    assert resp.status_code == 201 and resp.json()["classification"] == "confidential"
    resp = upload(authorized, None, "Private text.")
    assert resp.status_code == 202 and resp.json()["classification"] == "confidential"
    for invalid in ("restricted", "PUBLIC", ""):
        assert (
            authorized.post(
                "/documents", json={"name": "Invalid", "classification": invalid}
            ).status_code
            == 422
        )
        assert upload(authorized, invalid, "Invalid text.").status_code == 422
    with sessions() as session:
        doc = session.scalars(select(Document)).first()
        doc.classification = "unknown"
        with pytest.raises(IntegrityError):
            session.flush()


def test_legacy_vector_payload_keeps_confidential_owner_access(
    authorized, credentials, vector_store
):
    doc_id = upload(authorized, None, "The archive code is blue.").json()["document_id"]
    vector_store.client.set_payload(
        vector_store.collection,
        {"classification": "restricted"},
        document_filter(credentials["tenant_id"], doc_id),
        wait=True,
    )
    assert search(authorized, "archive code") == {doc_id}
    points, _ = vector_store.client.scroll(vector_store.collection)
    assert [p.payload["classification"] for p in points] == ["confidential"]
