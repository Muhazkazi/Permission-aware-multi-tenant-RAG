"""Build or resume a private MiniLM collection, then atomically publish it in SQL."""

import argparse
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from app.db.models import Document, DocumentChunk, Tenant, VectorIndex
from app.db.models.document import DocumentStatus
from app.db.session import get_session_factory
from app.services import minilm
from app.services.embeddings import semantic_embeddings
from app.services.vector_store import (
    VectorStore,
    acl_payload,
    document_filter,
    get_vector_store,
)


def _lock_sqlite(db):
    if db.get_bind().dialect.name == "sqlite":
        db.execute(update(VectorIndex).where(False).values(run_id=None))


def _start(sessions, base, run_id, restart):
    with sessions.begin() as db:
        _lock_sqlite(db)
        state = db.get(VectorIndex, 1, with_for_update=True)
        if state is None:
            state = VectorIndex(id=1, base=base.collection, revision=minilm.REVISION)
            db.add(state)
        if state.base != base.collection or state.revision != minilm.REVISION:
            raise ValueError("Index configuration mismatch.")
        if state.building and not restart:
            if state.building in (state.active, state.base):
                raise ValueError("Cannot write into a live collection.")
            if not base.client.collection_exists(state.building):
                raise ValueError("Build collection missing. Use --restart.")
        else:
            name = "minilm_" + uuid4().hex
            if base.client.collection_exists(name) or name == base.collection:
                raise ValueError("Collection name collision.")
            state.building = name
        target = VectorStore(base.client, state.building, minilm.DIMENSION)
        target.ensure_collection()
        # A resumed process supersedes any previous writer between documents.
        state.run_id = run_id
        return target


def _check_run(db, target, run_id, *, publish=False):
    state = db.get_one(VectorIndex, 1, with_for_update={"read": not publish})
    if state.run_id != run_id or state.building != target.collection:
        raise RuntimeError("Reindex run superseded.")
    return state


def _snapshot(doc):
    if doc.status != DocumentStatus.READY:
        return (doc.tenant_id, doc.status)
    return (
        doc.tenant_id,
        doc.status,
        acl_payload(doc),
        sorted(
            (c.id, c.tenant_id, c.qdrant_point_id, c.chunk_index, c.content_hash)
            for c in doc.chunks
        ),
    )


def _inventory(target, doc):
    # Administrative inventory of this document only. No vector ranking or text.
    result = {}
    offset = None
    while True:
        points, offset = target.client.scroll(
            target.collection,
            scroll_filter=document_filter(doc.tenant_id, doc.id),
            offset=offset,
            limit=128,
            with_payload=True,
            with_vectors=False,
        )
        result.update((str(p.id), p.payload) for p in points)
        if offset is None:
            return result


def _reconcile(db, target, encoder, doc):
    # Ready chunks are immutable. Their stable point IDs in this private
    # collection are durable checkpoints, including partially written batches.
    existing = _inventory(target, doc)
    if doc.status != DocumentStatus.READY:
        if existing:
            target.delete_document(doc.tenant_id, doc.id)
            if _inventory(target, doc):
                raise RuntimeError("Unconfirmed vector deletion.")
        return
    chunks = {c.qdrant_point_id: c for c in doc.chunks}
    if any(
        c.tenant_id != doc.tenant_id or c.document_id != doc.id for c in chunks.values()
    ):
        raise ValueError("Invalid chunk scope.")
    if existing.keys() - chunks.keys():
        target.delete_document(doc.tenant_id, doc.id)
        existing = {}
    acl = acl_payload(doc)

    def matches(payload, chunk):
        return (
            payload.get("chunk_id") == chunk.id
            and payload.get("chunk_index") == chunk.chunk_index
            and payload.get("status") == DocumentStatus.READY
        )

    def stale_acl(points):
        return any(p.get(k) != v for p in points.values() for k, v in acl.items())

    missing = [
        c.id for pid, c in chunks.items() if not matches(existing.get(pid, {}), c)
    ]
    for start in range(0, len(missing), 64):
        batch = db.scalars(
            select(DocumentChunk).where(
                DocumentChunk.tenant_id == doc.tenant_id,
                DocumentChunk.document_id == doc.id,
                DocumentChunk.id.in_(missing[start : start + 64]),
            )
        ).all()
        if len(batch) != len(missing[start : start + 64]):
            raise RuntimeError("Chunk registry changed.")
        target.upsert_document(doc, batch, encoder)
    if stale_acl(existing):
        target.sync_document_acl(doc)
    if missing or stale_acl(existing):
        saved = _inventory(target, doc)
        if (
            saved.keys() != chunks.keys()
            or stale_acl(saved)
            or any(not matches(saved[pid], c) for pid, c in chunks.items())
        ):
            raise RuntimeError("Unconfirmed vector publication.")


def reindex(sessions, base, *, restart=False):
    encoder = semantic_embeddings()
    encoder.embed("dimension check")
    run_id = str(uuid4())
    target = _start(sessions, base, run_id, restart)
    with sessions() as db:
        ids = db.scalars(select(Document.id).order_by(Document.id)).all()
    snapshots = {}
    documents = (
        select(Document)
        .order_by(Document.id)
        .options(
            selectinload(Document.permissions),
            selectinload(Document.user_permissions),
            selectinload(Document.chunks).defer(DocumentChunk.chunk_text),
        )
        .with_for_update()
    )
    for doc_id in ids:
        with sessions.begin() as db:
            _lock_sqlite(db)
            doc = db.scalars(documents.where(Document.id == doc_id)).one()
            _check_run(db, target, run_id)
            _reconcile(db, target, encoder, doc)
            snapshots[doc.id] = _snapshot(doc)

    _publish(sessions, target, run_id, documents, encoder, snapshots)
    return target.collection


def _publish(sessions, target, run_id, documents, encoder, snapshots):
    # Take the same tenant -> document locks as ACL edits and publication.
    # A fresh transaction avoids an earlier MySQL repeatable-read snapshot.
    # Workers that were waiting on these locks read the new pointer afterwards.
    with sessions.begin() as db:
        _lock_sqlite(db)
        db.scalars(select(Tenant.id).order_by(Tenant.id).with_for_update()).all()
        current = db.scalars(documents).all()
        state = _check_run(db, target, run_id, publish=True)
        for doc in current:
            if snapshots.get(doc.id) != _snapshot(doc):
                _reconcile(db, target, encoder, doc)
        if not target.client.collection_exists(target.collection):
            raise RuntimeError("Build collection disappeared.")
        state.active = target.collection
        state.building = state.run_id = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--restart", action="store_true", help="Abandon an incomplete build."
    )
    args = parser.parse_args()
    try:
        name = reindex(get_session_factory(), get_vector_store(), restart=args.restart)
    except Exception as exc:
        raise SystemExit(f"Reindex failed ({type(exc).__name__}).") from None
    print(f"Active MiniLM collection {name}")


if __name__ == "__main__":
    main()
