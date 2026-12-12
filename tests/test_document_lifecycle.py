"""Durable work, stale vector snapshots and audit continuity across deletion."""

import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy import select, text

from app.core.config import get_settings
from app.db.models import (
    AdminAuditLog,
    Document,
    DocumentApproval,
    RetrievalAuditLog,
)
from app.services import document_jobs
from app.services.auth_sessions import now
from app.services.vector_store import document_filter
from tests.test_classification import offline as offline
from tests.test_document_management import admin as admin
from tests.test_document_management import member
from tests.test_retrieval import authorized as authorized
from tests.test_retrieval import search, upload


def queue(client, data=b"Pending private marker."):
    response = client.post(
        "/documents/upload",
        headers={
            "X-Filename": "pending.txt",
            "Content-Type": "text/plain",
            "X-Classification": "public",
        },
        content=data,
    )
    assert response.status_code == 202 and response.json()["status"] == "queued"
    return response.json()["document_id"]


def status(client, doc):
    response = client.get(f"/documents/{doc}/status")
    assert response.status_code == 200
    return response.json()


def expire(sessions, doc):
    with sessions.begin() as db:
        row = db.get(Document, doc)
        assert row.work_token and row.work_at
        row.work_at = now() - timedelta(seconds=1)


def points(store, tenant, doc):
    return store.client.scroll(
        store.collection, scroll_filter=document_filter(tenant, doc), limit=200
    )[0]


@pytest.mark.parametrize("failure", ["vectors", "file", "sql"])
def test_delete_then_retry_preserves_modern_and_legacy_audits(
    authorized, sessions, credentials, vector_store, monkeypatch, admin, failure
):
    client = authorized
    tid = credentials["tenant_id"]
    uid = client.get("/auth/me").json()["user_id"]
    target = upload(client, "Private search phrase.")
    anchor = upload(client, "Other phrase.")
    path = f"/documents/{target}"
    audit = "/audit" + path
    reader, rid, _ = member(sessions, tid, "staff")
    for kind, recipient in (("users", reader), ("roles", rid)):
        result = client.put(f"{path}/grants/{kind}/{recipient}", json={"confirm": True})
        assert result.status_code == 200
    assert {hit["document_id"] for hit in search(client)} == {target, anchor}
    with sessions.begin() as db:
        doc = db.get(Document, target)
        file = get_settings().upload_dir / doc.storage_key
        cid = doc.chunks[0].id
        db.add(
            RetrievalAuditLog(
                tenant_id=tid,
                user_id=uid,
                outcome="success",
                query_hash="0" * 64,
                retrieved_chunk_ids=[cid, "unrelated"],
            )
        )
    owner = client.headers["Authorization"]
    client.headers["Authorization"] = admin[2]
    member(sessions, tid, "admin")
    assert (
        client.put(
            f"{path}/grants/users/{admin[0]}",
            json={"confirm": True, "request_approval": True},
        ).status_code
        == 202
    )
    before = client.get(audit).json()
    assert len(before) == 2 and all(e["chunk_ids"] == [cid] for e in before)
    assert client.get(path).status_code == 404  # Admin without read.
    result = client.delete(path)
    assert result.status_code == 202
    assert result.json() == {
        "document_id": target,
        "status": "deleted",
        "cleanup_pending": True,
    }
    assert file.exists() and points(vector_store, tid, target)
    client.headers["Authorization"] = owner
    assert [h["document_id"] for h in search(client)] == [anchor]
    assert client.get(path).status_code == 404
    assert client.get(path + "/grants").status_code == 404
    assert client.patch(path, json={"name": "resurrect"}).status_code == 404
    assert (
        client.put(path + f"/grants/users/{uid}", json={"confirm": True}).status_code
        == 404
    )
    with monkeypatch.context() as patch:
        if failure == "vectors":
            patch.setattr(vector_store, "delete_document", Mock(side_effect=OSError()))
        elif failure == "file":
            patch.setattr(document_jobs, "remove_original", Mock(side_effect=OSError()))
        else:
            with sessions.begin() as db:
                db.execute(
                    text(
                        "CREATE TRIGGER reject_cleanup BEFORE INSERT "
                        "ON admin_audit_logs WHEN NEW.action = 'document.cleanup' "
                        "BEGIN SELECT RAISE(ABORT,'fail'); END"
                    )
                )
        assert client.run_worker()
        assert status(client, target)["cleanup_pending"]
        assert not client.run_worker()
        assert [h["document_id"] for h in search(client)] == [anchor]
        if failure == "sql":
            assert not file.exists()
            with sessions.begin() as db:
                db.execute(text("DROP TRIGGER reject_cleanup"))
    expire(sessions, target)
    assert client.run_worker()
    assert not client.run_worker()
    assert not file.exists() and not points(vector_store, tid, target)
    assert not status(client, target)["cleanup_pending"]
    assert not client.delete(path).json()["cleanup_pending"]
    with sessions() as db:
        row = db.get(Document, target)
        assert row.status == "deleted" and row.name == "notes.txt"
        assert not row.permissions and not row.user_permissions
        assert db.scalar(select(DocumentApproval.id)) is None
        assert [(c.id, c.chunk_text) for c in row.chunks] == [(cid, None)]
        assert db.scalars(
            select(AdminAuditLog.actor).filter_by(
                target=target, action="document.delete"
            )
        ).all() == [admin[0]]
        assert db.get(Document, anchor).chunks[0].chunk_text == "Other phrase."
    client.headers["Authorization"] = admin[2]
    assert client.get(audit).json() == before
    assert [r["document_id"] for r in client.get("/admin/documents").json()] == [anchor]


def test_crash_mid_batch_then_recover(
    authorized, sessions, credentials, vector_store, monkeypatch
):
    client = authorized
    tid = credentials["tenant_id"]
    anchor = upload(client)
    target = queue(client, b"Private search phrase. " * 3000)
    assert status(client, target)["status"] == "queued"
    assert [h["document_id"] for h in search(client)] == [anchor]
    original = vector_store.client.upsert

    def crash(*args, **kwargs):
        original(*args, **kwargs)
        raise SystemExit("simulated worker death")

    with monkeypatch.context() as patch:
        patch.setattr(vector_store.client, "upsert", crash)
        with pytest.raises(SystemExit):
            client.run_worker()
    staged = points(vector_store, tid, target)
    assert len(staged) == 64 and all(
        p.payload["status"] == "processing" for p in staged
    )
    assert status(client, target)["status"] == "processing"
    assert not client.run_worker()
    with sessions() as db:
        assert not db.get(Document, target).chunks
    assert [h["document_id"] for h in search(client)] == [anchor]
    assert (
        target
        not in client.post("/rag/query", json={"query": "Private search phrase"}).text
    )
    expire(sessions, target)
    assert client.run_worker()
    assert status(client, target)["status"] == "ready"
    current = points(vector_store, tid, target)
    assert len(current) > 64 and not {p.id for p in current}.intersection(
        p.id for p in staged
    )
    with sessions() as db:
        assert {p.id for p in current} == {
            c.qdrant_point_id for c in db.get(Document, target).chunks
        }
    assert target in {h["document_id"] for h in search(client)}


def test_delete_during_extraction_fences_worker(authorized, monkeypatch, sessions):
    client = authorized
    doc = queue(client)
    original = document_jobs.extract_text

    def remove(*args):
        assert status(client, doc)["status"] == "processing"
        assert client.delete(f"/documents/{doc}").status_code == 202
        return original(*args)

    monkeypatch.setattr(document_jobs, "extract_text", remove)
    assert client.run_worker()
    assert status(client, doc)["status"] == "deleted"
    assert client.run_worker()
    assert not status(client, doc)["cleanup_pending"]
    with sessions() as db:
        assert not db.get(Document, doc).chunks
    assert search(client) == []


def test_failed_delete_audit_rolls_back(authorized, sessions):
    doc = upload(authorized)
    with sessions.begin() as db:
        db.execute(
            text(
                "CREATE TRIGGER reject_delete BEFORE INSERT ON admin_audit_logs "
                "BEGIN SELECT RAISE(ABORT,'fail'); END"
            )
        )
    assert authorized.delete(f"/documents/{doc}").status_code >= 400
    assert not authorized.run_worker()
    assert search(authorized)[0]["document_id"] == doc


def test_crash_after_publish_before_sql_commit_then_delete(
    authorized, sessions, credentials, vector_store, monkeypatch
):
    anchor = upload(authorized)
    doc = queue(authorized)
    publish = vector_store.publish_document

    def crash(row):
        publish(row)
        raise SystemExit()

    monkeypatch.setattr(vector_store, "publish_document", crash)
    with pytest.raises(SystemExit):
        authorized.run_worker()
    staged = points(vector_store, credentials["tenant_id"], doc)
    assert staged and all(p.payload["status"] == "ready" for p in staged)
    assert status(authorized, doc)["status"] == "processing"
    assert [h["document_id"] for h in search(authorized)] == [anchor]
    with sessions() as db:
        assert not db.get(Document, doc).chunks
    assert authorized.delete(f"/documents/{doc}").status_code == 202
    assert authorized.run_worker()
    assert not points(vector_store, credentials["tenant_id"], doc)
    assert status(authorized, doc)["status"] == "deleted"


def test_worker_refuses_foreign_storage_key(authorized, sessions):
    original = upload(authorized)
    _, _, authorized.headers["Authorization"] = member(sessions, None, "admin")
    foreign = queue(authorized)
    with sessions.begin() as db:
        key = db.get(Document, original).storage_key
        db.get(Document, foreign).storage_key = key
    assert authorized.run_worker()
    assert status(authorized, foreign)["status"] == "failed"
    assert search(authorized) == []
    assert authorized.delete(f"/documents/{foreign}").status_code == 202
    assert authorized.run_worker()
    assert status(authorized, foreign)["cleanup_pending"]
    assert (get_settings().upload_dir / key).is_file()


def test_metadata_only_and_queued_delete(authorized):
    metadata = authorized.post("/documents", json={"name": "No original"}).json()
    for doc in (metadata["document_id"], queue(authorized)):
        assert authorized.delete(f"/documents/{doc}").status_code == 202
    assert authorized.run_worker()
    assert authorized.run_worker()
    assert not authorized.run_worker()
    assert authorized.get("/documents").json() == []
    assert not any(p.is_file() for p in get_settings().upload_dir.rglob("*"))


@pytest.mark.parametrize("state", ["queued", "processing", "failed", "deleted"])
@pytest.mark.parametrize("endpoint", ["/retrieval/search", "/rag/query"])
def test_stale_and_forged_hits_blocked_independently(
    authorized, sessions, vector_store, monkeypatch, caplog, state, endpoint
):
    client = authorized
    target = upload(client, "Forbidden-987 search phrase.")
    anchor = upload(client, "Visible evidence.")
    with sessions.begin() as db:
        row = db.get(Document, target)
        row.status = state
        point = row.chunks[0].qdrant_point_id
    query = Mock(wraps=vector_store.client.query_points)
    monkeypatch.setattr(vector_store.client, "query_points", query)
    request = {"query": "search phrase", "top_k": 1}
    result = client.post(endpoint, json=request)
    assert result.status_code == 200
    filters = {f.key: f.match for f in query.call_args.kwargs["query_filter"].must}
    assert filters["document_id"].any == [anchor] and filters["status"].value == "ready"
    assert target not in result.text and "Forbidden-987" not in result.text
    monkeypatch.setattr(
        vector_store, "search", lambda *args: [SimpleNamespace(id=point, score=1)]
    )
    result = client.post(endpoint, json=request)
    assert result.status_code == 200
    assert target not in result.text and "Forbidden-987" not in result.text
    dropped = [
        json.loads(r.getMessage())
        for r in caplog.records
        if r.name == "app.services.retrieval"
    ]
    assert any(
        d["reason"] == "access_denied" and d["point_id"] == point for d in dropped
    )
    assert "Forbidden-987" not in caplog.text


def test_vector_status_and_legacy_repair(authorized, credentials, vector_store):
    doc = upload(authorized)
    selector = document_filter(credentials["tenant_id"], doc)
    for state in ("processing", "deleted", "queued", "failed"):
        vector_store.client.set_payload(
            vector_store.collection, {"status": state}, selector
        )
        assert search(authorized) == []
    vector_store.client.delete_payload(vector_store.collection, ["status"], selector)
    assert search(authorized)[0]["document_id"] == doc
