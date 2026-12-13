"""Inspect the primary database, private files and active vector collection."""

import argparse
import json
import os
import re
from collections import Counter
from hashlib import sha256

from qdrant_client import models as m
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import Document, DocumentChunk, Reservation, Tenant
from app.db.session import get_session_factory
from app.services import quota
from app.services.private_storage import (
    original_size,
    remove_original,
    tenant_directory,
)
from app.services.vector_store import document_filter, equals, get_vector_store


def _keys(root, tid):
    namespace = sha256(tid.encode()).hexdigest()
    path = root / namespace
    if not path.exists():
        return
    with tenant_directory(root, namespace, create=False) as fd:
        for leaf in os.listdir(path if fd is None else fd):
            if re.fullmatch("[a-f0-9]{32}", leaf):
                key = f"{namespace}/{leaf}"
                original_size(root, tid, key)
                yield key


def _files(sessions, root, tid, apply, counts):
    for key in _keys(root, tid):
        with sessions.begin() as db:
            # Lock in the same order as the uploader. Never remove a file
            # owned by a live reservation, durable job, or pending cleanup.
            item = db.scalars(
                select(Reservation)
                .filter_by(tenant_id=tid, storage_key=key)
                .with_for_update()
            ).first()
            if item and item.state != "released":
                continue
            doc = db.scalars(
                select(Document)
                .filter_by(tenant_id=tid, storage_key=key)
                .with_for_update()
            ).first()
            if doc and (doc.status not in ("deleted", "failed") or doc.work_at):
                continue
            counts["orphan_files"] += 1
            if apply:
                remove_original(root, tid, key)


def _vectors(sessions, store, tid, apply, counts):
    # Operator inventory only. No ranking, vectors, ACL payloads or content.
    # Pin the published collection. Never modify a private reindex build.
    with sessions.begin() as db:
        target = store.active(db, writing=True)
        if not target.client.collection_exists(target.collection):
            return
        offset = None
        while True:
            page, offset = target.client.scroll(
                target.collection,
                scroll_filter=m.Filter(must=[equals("tenant_id", tid)]),
                offset=offset,
                limit=128,
                with_vectors=False,
                with_payload=["tenant_id", "document_id"],
            )
            for point in page:
                payload = point.payload or {}
                did = payload.get("document_id")
                if (
                    payload.get("tenant_id") != tid
                    or not isinstance(did, str)
                    or not did.strip()
                ):
                    raise ValueError("Malformed point scope.")
                doc = db.scalars(
                    select(Document).filter_by(tenant_id=tid, id=did).with_for_update()
                ).first()
                if doc and (doc.work_at or doc.status in ("queued", "processing")):
                    continue
                chunk = db.scalars(
                    select(DocumentChunk.id)
                    .where(
                        DocumentChunk.qdrant_point_id == str(point.id),
                        DocumentChunk.chunk_text.is_not(None),
                    )
                    .with_for_update()
                ).first()
                if chunk:
                    continue
                counts["orphan_vectors"] += 1
                if apply:
                    scope = document_filter(tid, did)
                    scope.must.append(m.HasIdCondition(has_id=[point.id]))
                    target.client.delete(target.collection, scope, wait=True)
            if offset is None:
                return


def reconcile(sessions, settings, store, *, apply=False):
    counts = Counter(expired=0, orphan_files=0, orphan_vectors=0)
    with sessions() as db:
        tenants = db.scalars(select(Tenant.id)).all()
    for tid in tenants:
        with sessions() as db:
            expired = db.scalars(
                select(Reservation.id).where(
                    Reservation.tenant_id == tid,
                    Reservation.state == "receiving",
                    Reservation.expires <= quota.now(),
                )
            ).all()
        for operation in expired:
            with sessions.begin() as db:
                if not apply or quota.abandon(
                    db, tid, operation, settings, expired_only=True
                ):
                    counts["expired"] += 1
        _files(sessions, settings.upload_dir, tid, apply, counts)
        _vectors(sessions, store, tid, apply, counts)
        if apply:
            with sessions.begin() as db:
                quota.counters(db, tid, settings)
    return {"dry_run": not apply, **counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Remove confirmed orphans")
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                reconcile(
                    get_session_factory(),
                    get_settings(),
                    get_vector_store(),
                    apply=args.apply,
                )
            )
        )
    except Exception:
        raise SystemExit(
            "Reconciliation incomplete. Check storage and primary services."
        ) from None


if __name__ == "__main__":
    main()
