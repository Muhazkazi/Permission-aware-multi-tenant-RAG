"""Exercise real document locks, the worker and Qdrant without downloading weights."""

from unittest.mock import Mock, patch

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine

from app.db.models import VectorIndex
from app.services import embeddings, minilm
from app.services import vector_store as stores
from app.services.document_acl import change_classification, change_read_grant
from app.services.embeddings import Embeddings
from scripts import reindex
from tests.test_document_lifecycle import points, queue
from tests.test_document_management import member
from tests.test_retrieval import authorized as authorized
from tests.test_retrieval import search, upload


@pytest.fixture
def encoder(monkeypatch):
    encode = Mock(return_value=[1.0] + [0.0] * 383)
    model = Embeddings(384, encode)
    monkeypatch.setattr(stores, "semantic_embeddings", lambda: model)
    monkeypatch.setattr(reindex, "semantic_embeddings", lambda: model)
    return encode


def test_resumes_after_lost_ack_without_reembedding(
    authorized, sessions, vector_store, encoder, credentials
):
    doc = upload(authorized)
    client = vector_store.client
    original = client.upsert

    def interrupted(*args, **kwargs):
        original(*args, **kwargs)
        raise OSError()

    with patch.object(client, "upsert", interrupted), pytest.raises(OSError):
        reindex.reindex(sessions, vector_store)
    with sessions() as db:
        staging = db.get_one(VectorIndex, 1).building
        assert staging != vector_store.collection
        assert vector_store.active(db) is vector_store
    assert search(authorized)[0]["document_id"] == doc
    encoder.reset_mock()
    assert reindex.reindex(sessions, vector_store) == staging
    encoder.assert_called_once_with("dimension check")
    assert search(authorized)[0]["document_id"] == doc
    assert encoder.call_count == 2
    with sessions() as db:
        assert db.get_one(VectorIndex, 1).building is None
        target = vector_store.active(db)
    tid = credentials["tenant_id"]
    assert points(target, tid, doc)
    later = upload(authorized)
    assert points(target, tid, later) and not points(vector_store, tid, later)
    assert authorized.delete(f"/documents/{later}").status_code == 202
    assert authorized.run_worker()
    assert not points(target, tid, later)


def test_cutover_replays_revoke_grant_classification_delete_and_publication(
    authorized, sessions, vector_store, encoder, credentials, monkeypatch
):
    tid = credentials["tenant_id"]
    user, role, bearer = member(sessions, tid, "staff")
    _, _, foreign = member(sessions, None, "staff")
    remove, add, restrict, deleted = [upload(authorized) for _ in range(4)]

    def edit(fn, doc, **kwargs):
        with sessions() as db:
            fn(db, vector_store, tenant_id=tid, document_id=doc, **kwargs)

    edit(change_read_grant, remove, role_id=role, grant=True)
    edit(change_classification, restrict, classification="public")
    pending = queue(authorized)
    publish = reindex._publish

    def concurrent(*args):
        with sessions() as db:
            assert vector_store.active(db) is vector_store
        edit(change_read_grant, remove, role_id=role, grant=False)
        edit(change_read_grant, add, user_id=user, grant=True)
        edit(change_classification, restrict, classification="confidential")
        assert authorized.run_worker()
        assert authorized.delete(f"/documents/{deleted}").status_code == 202
        publish(*args)

    monkeypatch.setattr(reindex, "_publish", concurrent)
    reindex.reindex(sessions, vector_store)
    with sessions() as db:
        target = vector_store.active(db)
    assert role not in points(target, tid, remove)[0].payload["allowed_roles"]
    assert user in points(target, tid, add)[0].payload["allowed_users"]
    assert points(target, tid, restrict)[0].payload["classification"] == "confidential"
    assert not points(target, tid, deleted)
    assert points(target, tid, pending)
    authorized.headers["Authorization"] = bearer
    assert {h["document_id"] for h in search(authorized)} == {pending, add}
    edit(change_read_grant, add, user_id=user, grant=False)
    assert user not in points(target, tid, add)[0].payload["allowed_users"]
    assert {h["document_id"] for h in search(authorized)} == {pending}
    authorized.headers["Authorization"] = foreign
    assert search(authorized) == []


def test_incomplete_writes_and_missing_target_never_replace_live_index(
    authorized, sessions, vector_store, encoder
):
    upload(authorized)
    name = reindex.reindex(sessions, vector_store)
    with (
        patch.object(vector_store.client, "upsert"),
        pytest.raises(RuntimeError, match="Unconfirmed"),
    ):
        reindex.reindex(sessions, vector_store)
    with sessions() as db:
        state = db.get_one(VectorIndex, 1)
        assert state.active == name != state.building
        vector_store.client.delete_collection(state.building)
    with pytest.raises(ValueError, match="missing"):
        reindex.reindex(sessions, vector_store)
    assert search(authorized)
    assert reindex.reindex(sessions, vector_store, restart=True) != name


def test_missing_or_corrupt_model_fails_before_any_build(tmp_path, monkeypatch):
    monkeypatch.setattr(minilm, "directory", lambda _: tmp_path)
    embeddings.semantic_embeddings.cache_clear()
    with pytest.raises(FileNotFoundError):
        embeddings.semantic_embeddings()
    (tmp_path / "model.safetensors").write_bytes(b"invalid")
    with pytest.raises(ValueError, match="checksum"):
        embeddings.semantic_embeddings()


def test_offline_model_verifies_and_normalizes(tmp_path, monkeypatch):
    model = Mock()
    model.get_sentence_embedding_dimension.return_value = 384
    model.encode.return_value = [1] * 384
    monkeypatch.setattr(minilm, "directory", lambda _: tmp_path)
    monkeypatch.setattr(minilm, "verify", Mock())
    monkeypatch.setattr(embeddings, "_sentence_model", Mock(return_value=model))
    embeddings.semantic_embeddings.cache_clear()
    try:
        assert len(embeddings.semantic_embeddings().embed("hello")) == 384
        minilm.verify.assert_called_once_with(tmp_path)
        model.encode.assert_called_once_with(
            "hello", normalize_embeddings=True, show_progress_bar=False
        )
    finally:
        embeddings.semantic_embeddings.cache_clear()


def test_migration_preserves_base_and_protects_cutover():
    migration = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(
        "20261213_0013"
    )
    assert migration.down_revision == "20261213_0012"
    with create_engine("sqlite://").begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            migration.module.upgrade()
            assert not conn.exec_driver_sql("SELECT * FROM vector_index").all()
            conn.execute(
                VectorIndex.__table__.insert(),
                dict(id=1, base="old", revision=minilm.REVISION, active="new"),
            )
            with pytest.raises(RuntimeError, match="routing"):
                migration.module.downgrade()
