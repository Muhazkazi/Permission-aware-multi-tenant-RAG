"""SQL leases, crash recovery, shared limits and offline reconciliation."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from qdrant_client import models as m
from sqlalchemy import create_engine, delete

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.models import Counter, Document, Reservation, Tenant
from app.db.session import create_session_factory
from app.services import document_jobs, quota
from app.services.private_storage import tenant_directory
from app.services.vector_store import document_filter
from scripts.reconcile import reconcile
from tests.test_document_lifecycle import queue
from tests.test_management import admin as admin
from tests.test_retrieval import actor, upload
from tests.test_retrieval import authorized as authorized


def test_competing_replicas(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "quotas.sqlite"))
    Base.metadata.create_all(engine)
    sessions = create_session_factory(engine)
    settings = Settings(
        _env_file=None,
        upload_dir=tmp_path / "uploads",
        global_upload_slots=2,
        tenant_upload_slots=1,
    )
    with sessions.begin() as db:
        db.add_all(Tenant(name=n, id=n) for n in ("first", "second", "third"))
    barrier = Barrier(6)

    def attempt(i):
        barrier.wait()
        with sessions.begin() as db:
            try:
                quota.reserve(db, "first", str(uuid4()), settings)
                return 202
            except HTTPException as error:
                return error.status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sorted(pool.map(attempt, range(6))) == [202] + [429] * 5
    with sessions.begin() as db:
        operation = str(uuid4())
        first = quota.reserve(db, "second", operation, settings)
        assert quota.reserve(db, "second", operation, settings).id == first.id
    with sessions.begin() as db:
        with pytest.raises(HTTPException) as error:
            quota.reserve(db, "third", str(uuid4()), settings)
        assert error.value.status_code == 503
        assert db.get(Counter, "global").slots == 2
        assert db.get(Counter, "t:second").uploads == 1
    engine.dispose()


def test_usage_charge_overlap_rebuild_and_cleanup(
    authorized, admin, sessions, monkeypatch
):
    settings = get_settings()
    monkeypatch.setattr(settings, "chunk_size", 6)
    monkeypatch.setattr(settings, "chunk_overlap", 2)
    data = "abcdefgh界".encode()
    doc = queue(authorized, data)

    def usage():
        return authorized.get("/admin/usage").json()

    before = usage()
    assert before["active_uploads"] == before["documents"] == 1
    assert before["reserved_bytes"] == settings.max_upload_bytes + quota.CHUNK_BUDGET
    assert authorized.run_worker()
    with sessions() as db:
        size = len(data) + sum(
            len(c.chunk_text.encode()) for c in db.get(Document, doc).chunks
        )
    assert size > 2 * len(data)
    assert usage()["used_bytes"] == size
    assert usage()["reserved_bytes"] == 0
    # Simulate upgrading a populated deployment with no accounting tables.
    with sessions.begin() as db:
        db.execute(delete(Reservation))
        db.execute(delete(Counter))
    assert usage()["used_bytes"] == size
    assert authorized.delete("/documents/" + doc).status_code == 202
    with monkeypatch.context() as patch:

        def fail(*args):
            raise OSError

        patch.setattr(document_jobs, "remove_original", fail)
        assert authorized.run_worker()
        assert usage()["used_bytes"] == size
    with sessions.begin() as db:
        db.get(Document, doc).work_at = quota.now()
    assert authorized.run_worker()
    assert usage()["used_bytes"] == usage()["documents"] == 0


def test_query_limit_shared_by_both_endpoints_and_resets(
    authorized, sessions, credentials, monkeypatch
):
    monkeypatch.setattr(get_settings(), "tenant_daily_queries", 1)

    def query(url):
        return authorized.post(url, json={"query": "policy"}).status_code

    assert query("/rag/query") == 200
    assert query("/retrieval/search") == 429
    with sessions.begin() as db:
        db.get(Counter, "t:" + credentials["tenant_id"]).day -= timedelta(days=1)
    assert query("/retrieval/search") == 200
    assert query("/rag/query") == 429
    _, authorized.headers["Authorization"] = actor(sessions)
    assert query("/rag/query") == 200


def test_admission_before_body_metadata_limits_and_headroom(
    authorized, monkeypatch, tmp_path
):
    settings = get_settings()

    def denied(status):
        def stream():
            raise AssertionError("Read a body without admission")
            yield b""

        result = authorized.post(
            "/documents/upload",
            content=stream(),
            headers={"Content-Type": "text/plain", "X-Filename": "test.txt"},
        )
        assert result.status_code == status

    with monkeypatch.context() as patch:
        patch.setattr(settings, "tenant_storage_bytes", 10)
        denied(429)
    with monkeypatch.context() as patch:
        patch.setattr(settings, "db_capacity_path", tmp_path / "sample")
        denied(503)
        settings.db_capacity_path.write_text("0 999999999999 999999 0 0")
        denied(503)
    with monkeypatch.context() as patch:
        patch.setattr(settings, "tenant_daily_uploads", 1)
        upload(authorized)
        denied(429)
    monkeypatch.setattr(settings, "tenant_document_limit", 1)
    assert authorized.post("/documents", json={"name": "test"}).status_code == 429
    denied(429)


def test_expired_receiving_fenced_after_uncertain_cleanup(
    sessions, credentials, vector_store, tmp_path, monkeypatch
):
    tid = credentials["tenant_id"]
    settings = Settings(_env_file=None, upload_dir=tmp_path / "private")
    op = str(uuid4())
    with sessions.begin() as db:
        item = quota.reserve(db, tid, op, settings)
        key = item.storage_key
        item.expires = quota.now() - timedelta(seconds=1)
    with tenant_directory(settings.upload_dir, key.split("/")[0]):
        path = settings.upload_dir / key
        path.write_bytes(b"uncommitted")

    def run(apply=False):
        return reconcile(sessions, settings, vector_store, apply=apply)

    assert run()["expired"] == 1 and path.exists()
    with monkeypatch.context() as patch:

        def fail(*args):
            raise OSError

        patch.setattr(quota, "remove_original", fail)
        with pytest.raises(OSError):
            run(True)
        with sessions() as db:
            assert db.get(Counter, "global").slots == 1
    assert run(True)["expired"] == 1 and not path.exists()
    assert run(True)["expired"] == 0
    with sessions.begin() as db:
        assert db.get(Counter, "global").slots == 0
        assert db.get(Counter, "t:" + tid).reserved_bytes == 0
        with pytest.raises(ValueError):
            quota.check(db.get(Reservation, op), 1, "receiving")
        assert not quota.abandon(db, tid, op, settings)


def test_orphans_dry_run_and_live_job_protection(
    authorized, sessions, credentials, vector_store
):
    tid = credentials["tenant_id"]
    settings = get_settings()
    live = upload(authorized)
    pending = queue(authorized)
    with sessions() as db:
        path = settings.upload_dir / db.get(Document, live).storage_key
    orphan = path.with_name(uuid4().hex)
    orphan.write_bytes(b"orphan")
    ids = [str(uuid4()), live, pending]
    vector_store.client.upsert(
        vector_store.collection,
        [
            m.PointStruct(
                id=str(uuid4()),
                vector=[0.0] * 32,
                payload={"tenant_id": tid, "document_id": did},
            )
            for did in ids
        ],
    )

    def run(apply=False):
        return reconcile(sessions, settings, vector_store, apply=apply)

    def count(did):
        return vector_store.client.count(
            vector_store.collection, count_filter=document_filter(tid, did)
        ).count

    expected = {"dry_run": True, "expired": 0, "orphan_files": 1, "orphan_vectors": 2}
    assert run() == expected
    assert orphan.exists() and count(live) == 2
    assert run(True) == dict(expected, dry_run=False)
    assert not orphan.exists() and path.exists()
    assert [count(did) for did in ids] == [0, 1, 1]
    assert run(True)["orphan_vectors"] == 0
    assert authorized.run_worker()


def test_reclaimed_worker_cannot_publish_or_refund(authorized, sessions):
    did = queue(authorized)
    with sessions.begin() as db:
        stale = document_jobs.claim(db)
    with sessions.begin() as db:
        db.get(Document, did).work_at = quota.now() - timedelta(seconds=1)
    with sessions.begin() as db:
        current = document_jobs.claim(db)
    assert current.generation > stale.generation
    with sessions.begin() as db:
        with pytest.raises(ValueError):
            quota.settle_job(db, stale, get_settings(), 20)
        with pytest.raises(ValueError):
            quota.settle_job(db, stale, get_settings())
        assert db.get(Counter, "global").slots == 1


def test_override_visible_and_enforced(authorized, admin, monkeypatch, credentials):
    monkeypatch.setattr(
        get_settings(),
        "quota_overrides",
        {credentials["tenant_id"]: {"tenant_document_limit": 1}},
    )
    assert authorized.get("/admin/usage").json()["document_limit"] == 1
    upload(authorized)
    assert authorized.post("/documents", json={"name": "metadata"}).status_code == 429


def test_capacity_samples_and_alerts(sessions, tmp_path, monkeypatch, caplog):
    import json
    import logging
    import time

    from app.services import capacity

    settings = Settings(
        _env_file=None,
        upload_dir=tmp_path / "private",
        db_capacity_path=tmp_path / "sample",
    )
    samples = {}
    caplog.set_level(logging.INFO, logger="capacity")
    path = settings.db_capacity_path
    path.write_text(f"{int(time.time())} 999999999999 9999 700 25")
    assert capacity.available(settings, 1, 1)
    capacity.monitor(sessions, settings, samples)
    path.write_text(f"{int(time.time())} 50000 2 710 30")
    assert not capacity.available(settings, 1, 1)
    capacity.monitor(sessions, settings, samples)
    alert = caplog.records[-1]
    assert alert.levelno == logging.ERROR
    data = json.loads(alert.message)
    assert data["binlog_bytes_growth"] == 5 and data["tablespace_bytes_growth"] == 10
    assert data["free_seconds_to_full"] is not None


def test_periodic_reaper_fences_only_expired_operations(
    sessions, credentials, tmp_path
):
    settings = Settings(_env_file=None, upload_dir=tmp_path / "private")
    tid = credentials["tenant_id"]
    with sessions.begin() as db:
        old = quota.reserve(db, tid, str(uuid4()), settings)
        old.expires = quota.now() - timedelta(seconds=1)
        active = quota.reserve(db, tid, str(uuid4()), settings)
    quota.reclaim_expired(sessions, settings)
    quota.reclaim_expired(sessions, settings)
    with sessions() as db:
        assert db.get(Reservation, old.id).state == "released"
        assert db.get(Reservation, active.id).state == "receiving"
        assert db.get(Counter, "global").slots == 1
