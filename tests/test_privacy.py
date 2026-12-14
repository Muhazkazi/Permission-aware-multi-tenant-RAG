"""From platform creation through irreversible, tenant-isolated closure."""

import json
import os
from datetime import timedelta
from secrets import token_urlsafe
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db import models as m
from app.schemas.management import CompanyInput
from app.services import auth_limits
from app.services.auth_sessions import digest, now
from app.services.management import (
    ManagementError,
    company_transaction,
    create_company,
    issue_invite,
)
from scripts import privacy
from tests.test_management import admin as admin
from tests.test_retrieval import actor, search, upload
from tests.test_retrieval import authorized as authorized


def test_company_lifecycle(client, sessions, vector_store, tmp_path, monkeypatch):
    settings = get_settings()
    root = tmp_path / "originals"
    monkeypatch.setattr(settings, "upload_dir", root)
    with sessions() as db:
        tid = create_company(db, CompanyInput(name="First", slug="first"), "operator")
        with company_transaction(db, tid, "operator") as scope:
            token = issue_invite(scope, "first@example.test", first_admin=True)
    password = token_urlsafe(30)
    assert (
        client.post(
            "/auth/invitations/accept", json=dict(token=token, password=password)
        ).status_code
        == 201
    )
    credentials = dict(
        email="first@example.test", password=password, company_slug="first"
    )
    bearer = (
        "Bearer " + client.post("/auth/login", json=credentials).json()["access_token"]
    )
    client.headers["Authorization"] = bearer
    uid = client.get("/auth/me").json()["user_id"]
    original = upload(client, "sensitive budget forecast")
    answer = client.post("/rag/query", json={"query": "budget forecast"}).json()
    assert answer["citations"][0]["document_id"] == original
    assert (
        client.post(
            "/feedback",
            json=dict(
                kind="answer",
                vote="up",
                request_id=answer["request_id"],
                comment="good",
            ),
        ).status_code
        == 204
    )
    _, client.headers["Authorization"] = actor(sessions)
    other_tid = client.get("/auth/me").json()["tenant_id"]
    foreign = upload(client, "foreign document")
    cache = auth_limits.backend()
    for company in (tid, other_tid):
        cache.set("__Host-rag-oidc:" + digest(company) + ":key", "opaque")
    auth_limits.account_limit("invite-issuer", tid, uid)
    issuer_key = f"rag:auth:invite-issuer:account:{digest(tid)}:*"
    assert cache.keys(issuer_key)
    cache.set("rag:ops:v1:worker", "shared")
    archive = tmp_path / "private.zip"
    privacy.export_company(sessions, tid, "operator", settings, vector_store, archive)
    with ZipFile(archive) as z:
        assert z.read("documents/0/original") == b"sensitive budget forecast"
        assert json.loads(z.read("queries.jsonl"))["content"] == "budget forecast"
        assert json.loads(z.read("feedback.jsonl"))["comment"] == "good"
        assert json.loads(z.read("documents/0/vectors.jsonl"))["vector"]
        assert (
            json.loads(z.read("documents/0/chunks.jsonl"))["text"]
            == "sensitive budget forecast"
        )
        content = b"".join(z.read(f) for f in z.namelist())
        for private in [
            foreign,
            other_tid,
            "foreign document",
            password,
            "password_hash",
            token,
            "totp_secret",
            bearer,
        ]:
            assert private.encode() not in content
    with pytest.raises(FileExistsError):
        privacy.export_company(
            sessions, tid, "operator", settings, vector_store, archive
        )
    client.headers["Authorization"] = bearer
    args = (sessions, tid, "operator", settings, vector_store, cache)
    with (
        patch.object(cache, "scan_iter", side_effect=TimeoutError),
        pytest.raises(TimeoutError),
    ):
        privacy.close_company(*args)
    assert client.get("/auth/me").status_code == 401
    assert client.post("/auth/login", json=credentials).status_code in (401, 404)
    with sessions() as db:
        assert db.get(m.Tenant, tid).closure_state == "closing"
    with (
        sessions() as db,
        pytest.raises(ManagementError),
        company_transaction(db, tid, "operator"),
    ):
        pytest.fail("Cannot reactivate a closing company")
    privacy.close_company(*args)
    privacy.close_company(*args)
    with sessions() as db:
        tenant = db.get(m.Tenant, tid)
        assert not tenant.is_active and tenant.closure_state == "closed"
        assert tenant.slug != "first" and tenant.name != "First"
        assert db.get(m.User, uid).email.endswith("@closed.invalid")
        for model in (
            m.Document,
            m.DocumentChunk,
            m.Role,
            m.UserRole,
            m.RetainedQuery,
            m.Feedback,
            m.Reservation,
            m.Counter,
            m.LoginSession,
            m.Invitation,
        ):
            assert not db.scalar(select(model).filter_by(tenant_id=tid))
        assert db.scalar(
            select(m.AdminAuditLog).filter_by(tenant_id=tid, action="privacy.closed")
        )
        assert db.get(m.RetrievalAuditLog, answer["request_id"]).query_text is None
    assert not list((root / digest(tid)).iterdir())
    assert not cache.exists("__Host-rag-oidc:" + digest(tid) + ":key")
    assert cache.exists("__Host-rag-oidc:" + digest(other_tid) + ":key")
    assert cache.exists("rag:ops:v1:worker")
    assert not cache.keys(issuer_key)
    assert not cache.keys(f"rag:auth:login:account:{digest('first')}:*")
    assert list((root / digest(other_tid)).iterdir())
    assert vector_store.client.count(vector_store.collection, exact=True).count == 1
    client.headers["Authorization"] = bearer
    assert client.get("/auth/me").status_code == 401
    with sessions() as db:
        other = db.scalar(select(m.User).filter_by(tenant_id=other_tid))
        from tests.test_retrieval import fresh_bearer

        client.headers["Authorization"] = fresh_bearer(sessions, other.id)
    assert search(client)[0]["document_id"] == foreign


def test_expiry_keeps_evidence_and_hides_legacy_text(
    authorized, admin, sessions, credentials, monkeypatch
):
    settings = get_settings()
    tid = credentials["tenant_id"]
    uid, _ = admin
    did = upload(authorized)
    search(authorized)
    stamp = now()
    with sessions.begin() as db:
        query = db.scalars(select(m.RetainedQuery)).one()
        query.created_at = stamp - timedelta(days=31)
        rid = query.request_id
        db.add(
            m.RetrievalAuditLog(
                tenant_id=tid,
                user_id=uid,
                query_hash="a" * 64,
                query_text="historical",
                outcome="success",
                created_at=stamp - timedelta(days=366),
                details_json={"documents": {did: ["chunk"]}},
            )
        )
        for days in (91, 89):
            db.add(
                m.Feedback(
                    tenant_id=tid,
                    user_id=uid,
                    kind="bug",
                    comment=str(days),
                    created_at=stamp - timedelta(days=days),
                )
            )
    assert authorized.get("/admin/feedback").json()["total"] == 1
    history = authorized.get(f"/audit/documents/{did}?start=2020-01-01&end=2090-01-01")
    assert history.status_code == 200 and "historical" not in history.text
    args = sessions, tid, "operator", settings
    plan = privacy.retention(*args)
    assert plan["legacy_text_review"] == plan["retrieval_audit_logs_review"] == 1
    with sessions() as db:
        assert db.get(m.RetainedQuery, rid)
    result = privacy.retention(*args, apply=True)
    assert result["retained_queries"] == result["feedback"] == 1
    with sessions() as db:
        assert not db.get(m.RetainedQuery, rid)
        assert len(db.scalars(select(m.RetrievalAuditLog)).all()) == 2
        assert db.scalars(select(m.Feedback.comment)).one() == "89"
    monkeypatch.setattr(settings, "feedback_retention_days", 60)
    assert privacy.retention(*args, apply=True)["feedback"] == 1


def test_log_rotations_and_operator_guard(tmp_path):
    from datetime import timezone

    old = now() - timedelta(days=31)
    log = tmp_path / f"rag-{old.date()}.jsonl"
    log.write_text("event")
    other = tmp_path / "other.jsonl"
    other.touch()
    assert privacy.expire_logs(tmp_path, 30, apply=True) == 0
    epoch = old.replace(tzinfo=timezone.utc).timestamp()
    os.utime(log, (epoch, epoch))
    assert privacy.expire_logs(tmp_path, 30) == 1 and log.exists()
    assert privacy.expire_logs(tmp_path, 30, apply=True) == 1
    assert other.exists() and not log.exists()
    runtime = "mysql+pymysql://runtime:dummy@mysql/db"
    for invalid in [
        runtime,
        runtime.replace("runtime", "root"),
        "sqlite://",
        runtime.replace("runtime", "operator") + "_other",
    ]:
        with pytest.raises(ValueError):
            privacy.operator_sessions(runtime, invalid)
