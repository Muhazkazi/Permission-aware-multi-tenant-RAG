"""SQL-backed ingestion and cleanup. Only the current claim can publish a job."""

from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import delete, false, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.upload_events import correlation_id, upload_event
from app.db.models import (
    AdminAuditLog,
    Document,
    DocumentApproval,
    DocumentChunk,
    DocumentPermission,
    DocumentUserPermission,
    Tenant,
)
from app.db.models.document import DocumentStatus as Status
from app.services import quota
from app.services.auth_sessions import now
from app.services.chunking import chunk_text
from app.services.document_acl import locked_document
from app.services.embeddings import Embeddings
from app.services.extraction import extract_text
from app.services.private_storage import read_original, remove_original
from app.services.vector_store import VectorStore


@dataclass(frozen=True)
class Job:
    tenant_id: str
    document_id: str
    token: str
    status: Status
    storage_key: str
    media_type: str | None
    recovering: bool
    generation: int


def claim(db: Session, settings: Settings | None = None) -> Job | None:
    """Serialize short claims. Expired processing jobs can be reclaimed after death."""
    if db.get_bind().dialect.name == "sqlite":
        # Acquire SQLite's writer lock before selecting a due job.
        db.execute(update(Document).where(false()).values(work_at=None))
    doc = db.scalar(
        select(Document)
        .where(Document.work_at <= now(), Document.status != Status.READY)
        .order_by(Document.work_at, Document.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if doc is None:
        return None
    quota.counters(db, doc.tenant_id, settings or get_settings())
    item = quota.locked(db, doc.tenant_id, doc.id)
    item.generation += 1
    recovering = doc.status == Status.PROCESSING
    if doc.status == Status.QUEUED:
        doc.status = Status.PROCESSING
        _record(db, doc, "document.processing")
    doc.work_token = str(uuid4())
    doc.work_at = now() + quota.LEASE
    if doc.status == Status.PROCESSING:
        if item.state not in ("queued", "processing"):
            raise ValueError("Invalid ingestion state.")
        item.state = "processing"
        item.expires = doc.work_at
    return Job(
        doc.tenant_id,
        doc.id,
        doc.work_token,
        Status(doc.status),
        doc.storage_key,
        doc.content_type,
        recovering,
        item.generation,
    )


def _current(db: Session, job: Job) -> Document | None:
    # Maintain tenant-before-document lock order with management writes. The
    # chunk and audit foreign keys need a shared tenant lock on MySQL anyway.
    db.scalars(
        select(Tenant.id).where(Tenant.id == job.tenant_id).with_for_update(read=True)
    ).one()
    doc = locked_document(db, job.tenant_id, job.document_id)
    if doc.work_token != job.token or not doc.work_at or doc.work_at <= now():
        return None  # Deleted during extraction or claimed by another worker.
    return doc


def _record(db: Session, doc: Document, action: str):
    db.add(
        AdminAuditLog(
            tenant_id=doc.tenant_id, actor="worker", action=action, target=doc.id
        )
    )


def _ingest(
    sessions: sessionmaker,
    job: Job,
    settings: Settings,
    store: VectorStore,
    encoder: Embeddings,
):
    stage = "storage"
    try:
        raw = read_original(
            settings.upload_dir,
            job.tenant_id,
            job.storage_key,
            settings.max_upload_bytes,
        )
        stage = "extraction"
        text = extract_text(raw, job.media_type)
        stage = "chunking"
        parts = chunk_text(text, settings.chunk_size, settings.chunk_overlap)
        if not parts:
            raise ValueError("No chunks.")
        with sessions.begin() as db:
            doc = _current(db, job)
            if doc is None:
                return
            item = quota.locked(db, job.tenant_id, job.document_id)
            quota.check(item, job.generation, "processing")
            item.expires = doc.work_at = now() + quota.LEASE
        stage = "indexing"
        with sessions.begin() as db:
            doc = _current(db, job)
            if doc is None or doc.status != Status.PROCESSING:
                return
            if not doc.tenant_id.strip():
                raise ValueError("Missing tenant.")
            target = store.active(db, writing=True)
            # The row lock serializes publication with deletion, ACL edits and
            # lease recovery. Never mix points from an interrupted earlier run.
            if job.recovering:
                target.delete_document(doc.tenant_id, doc.id)
            chunks = [
                DocumentChunk(
                    tenant_id=doc.tenant_id,
                    document_id=doc.id,
                    chunk_index=i,
                    chunk_text=part,
                    content_hash=sha256(part.encode()).hexdigest(),
                    token_count=len(part.split()),
                    qdrant_point_id=str(uuid4()),
                )
                for i, part in enumerate(parts)
            ]
            db.add_all(chunks)
            db.flush()

            def heartbeat():
                # The document lock fences recovery through this transaction.
                # Refresh the durable reservation outside it for long batches.
                if doc.work_at - now() < quota.LEASE / 2:
                    # SQLite cannot run a second writer during indexing.
                    separate = db.get_bind().dialect.name == "mysql"
                    with sessions.begin() if separate else nullcontext(db) as renewal:
                        item = quota.locked(renewal, job.tenant_id, job.document_id)
                        quota.check(item, job.generation, "processing")
                        doc.work_at = item.expires = now() + quota.LEASE
                        renewal.flush()

            target.upsert_document(
                doc, chunks, target.encoder(encoder), heartbeat=heartbeat
            )
            target.publish_document(doc)
            stage = "commit"
            actual = len(raw) + sum(len(part.encode()) for part in parts)
            quota.settle_job(db, job, settings, actual)
            doc.status = Status.READY
            doc.acl_sync_pending = False
            doc.work_at = doc.work_token = None
            _record(db, doc, "document.ready")
    except Exception:
        upload_event(stage, "failed")
        # If COMMIT actually succeeded, the claim is gone. Never clean up an
        # acknowledged or ambiguously committed ready document.
        with sessions.begin() as db:
            doc = _current(db, job)
            if doc is None or doc.status != Status.PROCESSING:
                return
            doc.status = Status.FAILED
            _record(db, doc, "document.failed")
        _cleanup(sessions, job, settings, store)


def _cleanup(sessions: sessionmaker, job: Job, settings: Settings, store: VectorStore):
    try:
        with sessions.begin() as db:
            doc = _current(db, job)
            if doc is None or doc.status not in (Status.DELETED, Status.FAILED):
                return
            store.active(db, writing=True).delete_document(doc.tenant_id, doc.id)
            remove_original(settings.upload_dir, doc.tenant_id, doc.storage_key)
            # Older append-only retrieval rows resolve IDs through this registry.
            db.execute(
                update(DocumentChunk)
                .where(
                    DocumentChunk.tenant_id == doc.tenant_id,
                    DocumentChunk.document_id == doc.id,
                )
                .values(chunk_text=None, content_hash="0" * 64, token_count=0)
            )
            if doc.status == Status.DELETED:
                for model in (
                    DocumentPermission,
                    DocumentUserPermission,
                    DocumentApproval,
                ):
                    db.execute(
                        delete(model).where(
                            model.tenant_id == doc.tenant_id,
                            model.document_id == doc.id,
                        )
                    )
                doc.metadata_json = None
            doc.work_at = doc.work_token = None
            quota.settle_job(db, job, settings)
            _record(db, doc, "document.cleanup")
    except Exception:
        # The committed lease is still due for retry. Both external operations
        # tolerate already-removed data following a partial cleanup.
        upload_event("cleanup", "failed")


def run_once(
    sessions: sessionmaker, settings: Settings, store: VectorStore, encoder: Embeddings
) -> bool:
    """Process at most one due job with its own sessions, never request state."""
    with sessions.begin() as db:
        job = claim(db, settings)
    if job is None:
        return False
    token = correlation_id.set(job.document_id.replace("-", ""))
    try:
        if job.status == Status.PROCESSING:
            _ingest(sessions, job, settings, store, encoder)
        else:
            _cleanup(sessions, job, settings, store)
    finally:
        correlation_id.reset(token)
    return True
