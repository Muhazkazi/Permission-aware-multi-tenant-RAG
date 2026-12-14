"""HTTP regressions at the boundary between vector search and SQL hydration."""

import json
import logging
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, event, select, true

from app.db.base import Base
from app.db.models import (
    Document,
    DocumentChunk,
    DocumentPermission,
    DocumentUserPermission,
    RetainedQuery,
    RetrievalAuditLog,
    Role,
    User,
    UserRole,
)
from app.db.session import create_session_factory
from app.main import app
from app.services import document_service, retrieval
from app.services.llm import LocalProvider, get_provider
from tests.test_retrieval import actor, fresh_bearer, upload
from tests.test_retrieval import authorized as authorized

ENDPOINTS = ["/retrieval/search", "/rag/query"]


@pytest.fixture
def sessions(tmp_path):
    # Separate connections. Explicit BEGIN pins the reader's snapshot while a
    # writer commits in WAL mode, including for read-only SELECT transactions.
    engine = create_engine(f"sqlite:///{tmp_path / 'snapshot.db'}")

    @event.listens_for(engine, "connect")
    def configure(connection, _):
        connection.isolation_level = None
        connection.execute("PRAGMA foreign_keys=ON")
        assert connection.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)

    @event.listens_for(engine, "begin")
    def begin(connection):
        connection.exec_driver_sql("BEGIN")

    try:
        Base.metadata.create_all(engine)
        yield create_session_factory(engine)
    finally:
        engine.dispose()


@pytest.fixture
def provider(monkeypatch):
    model = LocalProvider()
    spy = Mock(wraps=model.select)
    monkeypatch.setattr(model, "select", spy)
    monkeypatch.setitem(app.dependency_overrides, get_provider, lambda: model)
    return spy


def errors(caplog):
    return [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == retrieval.__name__ and record.levelno == logging.ERROR
    ]


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_mixed_points_and_broken_allowlist(
    endpoint,
    authorized,
    sessions,
    credentials,
    vector_store,
    provider,
    monkeypatch,
    caplog,
):
    client = authorized
    token = client.headers["Authorization"]
    tenant_id = credentials["tenant_id"]
    uid = client.get("/auth/me").json()["user_id"]
    first = upload(client, "Allowed evidence one.")
    second = upload(client, "Allowed evidence two.")
    _, client.headers["Authorization"] = actor(sessions, tenant_id)
    denied = upload(client, "Private same-tenant evidence.")
    _, client.headers["Authorization"] = actor(sessions)
    foreign = upload(client, "Private foreign evidence.")
    client.headers["Authorization"] = token

    with sessions() as session:
        chunks = {c.document_id: c for c in session.scalars(select(DocumentChunk))}
    unknown = str(uuid4())
    point_ids = [
        chunks[denied].qdrant_point_id,
        chunks[second].qdrant_point_id,
        chunks[foreign].qdrant_point_id,
        unknown,
        chunks[first].qdrant_point_id,
    ]
    monkeypatch.setattr(
        document_service, "_document_access_condition", lambda _: true()
    )

    def search(principal, documents, query, limit):
        assert denied in {doc.id for doc in documents}  # broken first SQL check
        return [
            SimpleNamespace(id=pid, score=1 - i / 10) for i, pid in enumerate(point_ids)
        ]

    monkeypatch.setattr(vector_store, "search", search)
    reads = []

    @event.listens_for(sessions.kw["bind"], "before_cursor_execute")
    def capture_content_reads(conn, cursor, statement, parameters, context, many):
        if statement.startswith("SELECT") and "document_chunks.chunk_text" in statement:
            reads.append(parameters)

    question = "allowed evidence"
    response = client.post(endpoint, json={"query": question})
    assert response.status_code == 200
    assert reads and all(
        tenant_id in params
        and set(params)
        <= {tenant_id, first, second, chunks[first].id, chunks[second].id}
        for params in reads
    )
    if endpoint == "/rag/query":
        provider.assert_called_once()
        hits = provider.call_args.args[1]
        assert [h.chunk_text for h in hits] == [
            "Allowed evidence two.",
            "Allowed evidence one.",
        ]
        assert [c["document_id"] for c in response.json()["citations"]] == [second]
    else:
        assert [hit["document_id"] for hit in response.json()] == [second, first]
    for doc_id in (denied, foreign):
        assert doc_id not in response.text and chunks[doc_id].id not in response.text
        assert chunks[doc_id].chunk_text not in response.text
    with sessions() as session:
        audit = session.scalars(select(RetrievalAuditLog)).one()
        assert audit.outcome == "success" and audit.details_json["dropped_count"] == 3
        assert audit.retrieved_chunk_ids == [chunks[second].id, chunks[first].id]
        alerts = errors(caplog)
        assert all(
            (a["event"], a["request_id"], a["tenant_id"], a["user_id"])
            == ("retrieval_hit_dropped", audit.id, tenant_id, uid)
            for a in alerts
        )
        assert {(a["point_id"], a["chunk_id"], a["reason"]) for a in alerts} == {
            (point_ids[0], chunks[denied].id, "access_denied"),
            (point_ids[2], None, "unknown_or_outside_tenant"),
            (unknown, None, "unknown_or_outside_tenant"),
        }
    assert question not in caplog.text
    assert all(c.chunk_text not in caplog.text for c in chunks.values())


def test_unavailable_text_and_invalid_point_id(
    authorized, sessions, vector_store, monkeypatch, caplog
):
    doc_id = upload(authorized)
    with sessions.begin() as session:
        chunk = session.scalars(
            select(DocumentChunk).where(DocumentChunk.document_id == doc_id)
        ).one()
        chunk.chunk_text = None  # Legacy registry entry without content.
    question = "do not log this malformed point ID"
    monkeypatch.setattr(
        vector_store,
        "search",
        lambda *args: [
            SimpleNamespace(id=chunk.qdrant_point_id, score=1.0),
            SimpleNamespace(id=question, score=0.5),
        ],
    )
    response = authorized.post("/retrieval/search", json={"query": question})
    assert response.status_code == 200 and response.json() == []
    alerts = errors(caplog)
    assert {a["reason"] for a in alerts} == {
        "unknown_or_outside_tenant",
        "chunk_unavailable",
    }
    assert any(a["point_id"].startswith("sha256:") for a in alerts)
    assert question not in caplog.text


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize(
    "change", ["direct_grant", "role_grant", "membership", "classify", "disable"]
)
def test_revocation_during_vector_search(
    endpoint,
    change,
    authorized,
    credentials,
    sessions,
    vector_store,
    provider,
    monkeypatch,
    caplog,
):
    doc_id = upload(authorized, "Previously visible evidence.")
    tenant_id = credentials["tenant_id"]
    uid, authorized.headers["Authorization"] = actor(sessions, tenant_id)
    with sessions.begin() as session:
        doc = session.get_one(Document, doc_id)
        if change == "direct_grant":
            session.add(
                DocumentUserPermission(
                    tenant_id=tenant_id, document_id=doc_id, user_id=uid
                )
            )
        elif change in ("role_grant", "membership"):
            role = Role(tenant_id=tenant_id, name="reviewer")
            session.add(UserRole(user=session.get_one(User, uid), role=role))
            session.add(DocumentPermission(document=doc, role=role))
        else:
            doc.classification = "public"
    authorized.headers["Authorization"] = fresh_bearer(sessions, uid)
    search = vector_store.search

    def search_then_revoke(principal, documents, query, limit):
        points = search(principal, documents, query, limit)
        assert len(points) == 1
        with sessions.begin() as writer:
            if change == "direct_grant":
                writer.execute(
                    delete(DocumentUserPermission).where(
                        DocumentUserPermission.document_id == doc_id
                    )
                )
            elif change == "role_grant":
                writer.execute(
                    delete(DocumentPermission).where(
                        DocumentPermission.document_id == doc_id
                    )
                )
            elif change == "membership":
                writer.execute(delete(UserRole).where(UserRole.user_id == uid))
            elif change == "classify":
                writer.get_one(Document, doc_id).classification = "confidential"
            else:
                writer.get_one(User, uid).is_active = False
        return points

    monkeypatch.setattr(vector_store, "search", search_then_revoke)
    response = authorized.post(endpoint, json={"query": "evidence"})
    assert response.status_code == 200
    assert (
        response.json()["citations"] if endpoint == "/rag/query" else response.json()
    ) == []
    assert "Previously visible" not in response.text
    provider.assert_not_called()
    with sessions() as session:
        audit = session.scalars(select(RetrievalAuditLog)).one()
        assert (
            audit.outcome == "no_results" and audit.details_json["dropped_count"] == 1
        )
        (alert,) = errors(caplog)
        assert alert["reason"] == "access_denied" and alert["request_id"] == audit.id


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("stage", ["search", "verification", "audit"])
def test_unexpected_failures_are_logged_and_fail_closed(
    endpoint,
    stage,
    authorized,
    sessions,
    vector_store,
    provider,
    monkeypatch,
    caplog,
):
    from sqlalchemy.orm import Session

    upload(authorized)
    fail = Mock(side_effect=RuntimeError("sensitive exception details"))
    if stage == "search":
        monkeypatch.setattr(vector_store, "search", fail)
    elif stage == "verification":
        monkeypatch.setattr(retrieval, "verify_hits", fail)
    else:
        monkeypatch.setattr(Session, "commit", fail)
    response = authorized.post(endpoint, json={"query": "private question"})
    assert response.status_code == 503 and response.json() == {
        "detail": "Search is unavailable."
    }
    provider.assert_not_called()
    records = errors(caplog)
    assert records[0]["reason"] == stage and records[0]["event"] == "retrieval_failed"
    if stage == "audit":
        assert records[-1]["reason"] == "error_audit"
    else:
        with sessions() as session:
            audit = session.scalars(select(RetrievalAuditLog)).one()
            assert audit.outcome == "error" and audit.id == records[0]["request_id"]
            assert audit.query_text is None
            retained = session.get_one(RetainedQuery, audit.id)
            assert retained.content == "private question"
    assert "sensitive exception details" not in caplog.text
    assert "private question" not in caplog.text
