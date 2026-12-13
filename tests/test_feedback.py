"""Exercise submission, ownership, review and export against real HTTP sessions."""

import json
import sys
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.models import Feedback, RetrievalAuditLog, User, UserRole
from app.main import app
from app.services.llm import LocalProvider, get_provider
from scripts import feedback_totals
from tests.test_rag_and_audit import ask, role_for
from tests.test_retrieval import actor, fresh_bearer, search, upload
from tests.test_retrieval import authorized as authorized


def test_ratings_belong_to_one_audited_answer(
    authorized, sessions, credentials, monkeypatch
):
    monkeypatch.setitem(app.dependency_overrides, get_provider, LocalProvider)
    client = authorized
    tid = credentials["tenant_id"]
    upload(client, "The launch code is blue.")
    result = client.post(
        "/rag/query",
        json={"query": "What is the launch code?"},
        headers={"Accept": "application/x-ndjson"},
    )
    assert result.status_code == 200
    answer = json.loads(result.text.splitlines()[-1])
    assert answer["passages"]
    rating = dict(
        kind="answer",
        request_id=answer["request_id"],
        vote="down",
        reason="bad_source",
        comment="  Out of date  ",
    )
    reviewer, bearer = actor(sessions, tid)
    role_for(sessions, reviewer, "admin")
    admin = {"Authorization": fresh_bearer(sessions, reviewer)}
    for token in (bearer, admin["Authorization"], actor(sessions)[1]):
        assert (
            client.post(
                "/feedback", json=rating, headers={"Authorization": token}
            ).status_code
            == 404
        )
    with sessions.begin() as db:
        db.add(
            Feedback(
                tenant_id=tid,
                user_id=reviewer,
                kind="answer",
                vote="down",
                request_id=answer["request_id"],
            )
        )
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
    search(client)
    with sessions() as db:
        plain = db.scalar(
            select(RetrievalAuditLog.id).where(
                RetrievalAuditLog.id != answer["request_id"]
            )
        )
    assert plain
    for invalid in (plain, str(uuid4())):
        assert (
            client.post("/feedback", json={**rating, "request_id": invalid}).status_code
            == 404
        )
    assert client.post("/feedback", json=rating).status_code == 204
    assert client.post("/feedback", json=rating).status_code == 409
    response = client.get(
        "/admin/feedback?kind=answer&status=new&vote=down&reason=bad_source",
        headers=admin,
    )
    assert (
        response.status_code == 200 and response.headers["cache-control"] == "no-store"
    )
    (row,) = response.json()["items"]
    assert set(row) == {
        "id",
        "kind",
        "status",
        "vote",
        "reason",
        "comment",
        "created_at",
    }
    assert row["comment"] == "Out of date"
    assert all(
        v not in response.text
        for v in (tid, answer["request_id"], "launch code", "blue", "notes.txt")
    )
    assert client.get("/admin/feedback?vote=up", headers=admin).json()["total"] == 0


def test_no_results_can_be_rated(authorized, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_provider, LocalProvider)
    answer = ask(authorized)
    assert not answer["passages"]
    assert (
        authorized.post(
            "/feedback",
            json=dict(kind="answer", request_id=answer["request_id"], vote="up"),
        ).status_code
        == 204
    )


def test_private_queue_and_operator_counts(
    authorized, sessions, credentials, monkeypatch, capsys
):
    client = authorized
    uid = client.get("/auth/me").json()["user_id"]
    tid = credentials["tenant_id"]
    product = {"kind": "product", "comment": "Private report"}
    for invalid in (
        {"comment": " "},
        {"comment": "x" * 2001},
        {"tenant_id": tid},
        {"user_id": uid},
        {"screenshot": "example"},
        {"request_id": str(uuid4())},
    ):
        response = client.post("/feedback", json={**product, **invalid})
        assert response.status_code == 422 and "Private report" not in response.text
    assert client.post("/feedback", json=product).status_code == 204
    with sessions() as db:
        fid = db.scalar(select(Feedback.id))
    path = "/admin/feedback"

    def review():
        return client.patch(f"{path}/{fid}", json={"status": "reviewed"})

    def denied(status):
        assert (
            client.get(
                path + "?tenant_id=" + tid, headers={"X-Role": "admin"}
            ).status_code
            == status
        )
        assert review().status_code == status

    rid = role_for(sessions, uid, "admin")
    denied(403)
    client.headers.pop("Authorization")
    denied(401)
    assert client.post("/feedback", json=product).status_code == 401
    outsider, _ = actor(sessions)
    role_for(sessions, outsider, "admin")
    client.headers["Authorization"] = fresh_bearer(sessions, outsider)
    assert client.get(path + "?tenant_id=" + tid).json() == {"items": [], "total": 0}
    assert review().status_code == 404
    assert (
        client.post(
            "/feedback", json={"kind": "bug", "comment": "Other company"}
        ).status_code
        == 204
    )
    client.headers["Authorization"] = fresh_bearer(sessions, uid)
    assert client.get(path + "?status=new").json()["total"] == 1
    assert review().status_code == 204
    assert client.get(path + "?status=new").json()["total"] == 0
    assert (
        client.patch(
            f"{path}/{fid}", json={"status": "resolved", "comment": "edit"}
        ).status_code
        == 422
    )
    assert client.patch(f"{path}/{fid}", json={"status": "resolved"}).status_code == 204
    assert (
        client.get(path + "?status=resolved").json()["items"][0]["comment"]
        == "Private report"
    )
    with sessions.begin() as db:
        db.delete(db.get(UserRole, (tid, uid, rid)))
    denied(403)
    with sessions.begin() as db:
        db.get(User, uid).is_active = False
    denied(401)
    assert client.post("/feedback", json=product).status_code == 401
    monkeypatch.setattr(feedback_totals, "get_session_factory", lambda: sessions)
    monkeypatch.setattr(sys, "argv", ["feedback_totals"])
    feedback_totals.main()
    assert json.loads(capsys.readouterr().out) == {
        "total": 2,
        "kind": {"product": 1, "bug": 1},
        "status": {"new": 1, "resolved": 1},
        "reason": {},
        "vote": {},
    }
