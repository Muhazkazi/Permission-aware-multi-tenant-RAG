"""Bounded positive scopes on every page and a separate fresh SQL decision."""

from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import Document, SecurityAlert
from app.services import retrieval
from app.services.vector_store import document_filter
from tests.test_retrieval import actor, upload
from tests.test_retrieval import authorized as authorized


@pytest.mark.parametrize("hybrid", [True, False])
def test_every_page_scoped_and_best_global_hit(
    authorized, monkeypatch, sessions, credentials, vector_store, hybrid
):
    monkeypatch.setattr(get_settings(), "hybrid_search", hybrid)
    monkeypatch.setattr(retrieval, "PAGE_SIZE", 2)
    me = authorized.headers["Authorization"]
    tid = credentials["tenant_id"]
    docs = {upload(authorized, "phrase " + str(i)) for i in range(5)}
    for tenant in (tid, None):
        _, authorized.headers["Authorization"] = actor(sessions, tenant)
        upload(authorized, "phrase")
    authorized.headers["Authorization"] = me
    client = vector_store.client
    with (
        patch.object(client, "query_points", wraps=client.query_points) as dense,
        patch.object(client, "scroll", wraps=client.scroll) as scroll,
    ):
        response = authorized.post(
            "/retrieval/search", json={"query": "phrase", "top_k": 2}
        )
    assert response.status_code == 200 and len(response.json()) == 2
    scopes = [call.kwargs["query_filter"] for call in dense.call_args_list]
    seen = set()
    assert len(scopes) == 3
    for scope in scopes:
        fields = {c.key: c.match for c in scope.must}
        assert fields["tenant_id"].value == tid and fields["status"].value == "ready"
        assert scope.should and 0 < len(fields["document_id"].any) <= 2
        assert not seen.intersection(fields["document_id"].any)
        seen.update(fields["document_id"].any)
        if hybrid:
            assert any(
                c.kwargs["scroll_filter"] is scope for c in scroll.call_args_list
            )
    assert seen == docs
    assert {r["document_id"] for r in response.json()} <= docs


def test_later_page_can_win_and_revoked_earlier_candidates_are_logged(
    authorized, sessions, monkeypatch, vector_store
):
    monkeypatch.setattr(retrieval, "PAGE_SIZE", 1)
    ids = sorted(upload(authorized, "topic") for _ in range(3))
    original = vector_store.search

    def rank(principal, docs, query, limit):
        points = original(principal, docs, query, limit)
        index = ids.index(docs[0].id)
        points[0].score = float(index) / 3
        if index == 1:
            with sessions.begin() as db:
                db.get(Document, ids[0]).status = "deleted"
        return points

    monkeypatch.setattr(vector_store, "search", rank)
    result = authorized.post("/retrieval/search", json={"query": "topic", "top_k": 1})
    assert result.status_code == 200
    assert [hit["document_id"] for hit in result.json()] == [ids[-1]]
    with sessions() as db:
        alert = db.scalars(select(SecurityAlert)).one()
        assert alert.reason == "access_denied"
        assert alert.request_id == result.headers["X-Request-ID"]


def test_repair_only_drifted_document(authorized, credentials, vector_store):
    for i in range(4):
        upload(authorized, str(i))
    target = upload(authorized, "repair")
    client = vector_store.client
    client.set_payload(
        vector_store.collection,
        {"allowed_users": []},
        document_filter(credentials["tenant_id"], target),
    )
    with patch.object(client, "set_payload", wraps=client.set_payload) as write:
        response = authorized.post("/retrieval/search", json={"query": "repair"})
    assert response.status_code == 200
    assert response.json()[0]["document_id"] == target
    write.assert_called_once()
