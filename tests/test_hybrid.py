"""Both search branches and the fusion boundary must reject forbidden content."""

from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import Document, RetrievalAuditLog
from app.services import retrieval
from app.services.vector_store import document_filter
from tests.test_retrieval import actor, upload
from tests.test_retrieval import authorized as authorized


@pytest.fixture(autouse=True)
def enable_hybrid(monkeypatch):
    monkeypatch.setenv("HYBRID_SEARCH", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.parametrize("endpoint", ["/retrieval/search", "/rag/query"])
def test_identical_filters_and_verified_fusion_inputs(
    authorized, sessions, credentials, vector_store, endpoint
):
    tid = credentials["tenant_id"]
    owner = authorized.headers["Authorization"]
    readable = upload(authorized, "Umbrella code is green.")
    stale = upload(authorized, "Umbrella code is pending.")
    vector_store.client.set_payload(
        vector_store.collection, {"status": "processing"}, document_filter(tid, stale)
    )
    denied = []
    for tenant in (tid, None):
        _, authorized.headers["Authorization"] = actor(sessions, tenant)
        denied.append(upload(authorized, "Umbrella code is forbidden."))
    authorized.headers["Authorization"] = owner
    client = vector_store.client
    with (
        patch.object(client, "query_points", wraps=client.query_points) as dense,
        patch.object(client, "scroll", wraps=client.scroll) as scroll,
        patch.object(retrieval, "fuse", wraps=retrieval.fuse) as fuse,
    ):
        response = authorized.post(
            endpoint, json={"query": "What is the umbrella code?", "top_k": 1}
        )
    assert response.status_code == 200
    scope = dense.call_args.kwargs["query_filter"]
    assert scroll.call_args.kwargs["scroll_filter"] is scope
    filters = {c.key: c.match for c in scope.must}
    assert filters["tenant_id"].value == tid and scope.should
    assert set(filters["document_id"].any) == {readable, stale}
    assert filters["status"].value == "ready"
    branches = fuse.call_args.args[0]
    assert [[h.document_id for h in branch] for branch in branches] == [
        [readable],
        [readable],
    ]
    assert readable in response.text and stale not in response.text
    assert all(doc not in response.text for doc in denied)
    with sessions() as db:
        log = db.scalars(select(RetrievalAuditLog)).one()
        assert len(log.retrieved_chunk_ids) == 1


def test_exact_keyword_can_recover_a_dense_miss(authorized, vector_store):
    matched = upload(authorized, "Audit code ZX901.")
    upload(authorized, "Unrelated meeting.")
    with patch.object(vector_store, "dense", return_value=[]):
        result = authorized.post("/retrieval/search", json={"query": "ZX901"})
    assert result.status_code == 200
    assert [hit["document_id"] for hit in result.json()] == [matched]


def test_forged_keyword_and_revoked_dense_candidates_never_reach_fusion(
    authorized, sessions, credentials, vector_store, caplog
):
    tid = credentials["tenant_id"]
    owner = authorized.headers["Authorization"]
    live = upload(authorized, "Allowed evidence.")
    _, authorized.headers["Authorization"] = actor(sessions, tid)
    forbidden = upload(authorized, "Forbidden evidence.")
    authorized.headers["Authorization"] = owner
    with sessions() as db:
        pid = db.get_one(Document, forbidden).chunks[0].qdrant_point_id
    original = retrieval.hybrid_candidates

    def tamper(*args):
        dense, keyword = original(*args)
        with sessions.begin() as db:
            db.get_one(Document, live).status = "deleted"
        return dense, [(pid, 1.0), *keyword]

    with (
        patch.object(retrieval, "hybrid_candidates", side_effect=tamper),
        patch.object(retrieval, "fuse", wraps=retrieval.fuse) as fuse,
    ):
        result = authorized.post("/retrieval/search", json={"query": "evidence"})
    assert result.status_code == 200 and result.json() == []
    assert fuse.call_args.args[0] == [[], []]
    with sessions() as db:
        log = db.scalars(select(RetrievalAuditLog)).one()
        assert log.details_json["dropped_count"] == 2
    assert "Forbidden evidence" not in caplog.text
