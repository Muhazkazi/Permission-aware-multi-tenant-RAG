"""Admission transactions. Lock global then tenant, then the operation.

A server-issued document UUID also identifies its reservation. Only receiving
operations can be abandoned without a document. Once queued, the durable job
owns recovery and slots stay charged through publication or confirmed cleanup.
"""

import logging
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import LargeBinary, cast, func, select
from sqlalchemy.dialects import mysql, sqlite
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import Counter, Document, DocumentChunk, Reservation, Tenant
from app.services.auth_sessions import now
from app.services.capacity import available
from app.services.private_storage import original_size, remove_original

LEASE = timedelta(minutes=2)
CHUNK_BUDGET = 8 * 1024**2


def _counter(db: Session, tid: str | None):
    # The upsert takes the writer lock even when concurrent replicas both
    # encounter a new company. FOR UPDATE avoids a stale MySQL snapshot.
    key = "t:" + tid if tid else "global"
    values = dict(scope=key, tenant_id=tid, day=now().date())
    if db.get_bind().dialect.name == "sqlite":
        stmt = sqlite.insert(Counter).values(**values).on_conflict_do_nothing()
    else:
        stmt = mysql.insert(Counter).values(**values).on_duplicate_key_update(scope=key)
    db.execute(stmt)
    row = db.scalars(
        select(Counter)
        .filter_by(scope=key)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()
    if row.day < now().date():
        row.day = now().date()
        row.uploads = row.queries = 0
    return row


def _bootstrap(db, total, tenant, settings):
    """First storage transaction accounts for pre-migration files and chunks."""
    tid = tenant.tenant_id
    docs = db.scalars(select(Document).filter_by(tenant_id=tid))
    for doc in docs:
        if doc.status in ("failed", "deleted") and doc.work_at is None:
            continue
        size = 0
        if not doc.storage_key.startswith(("pending/", "scale/")):
            try:
                size = original_size(settings.upload_dir, tid, doc.storage_key)
            except FileNotFoundError:
                if doc.status == "ready":
                    raise
                size = settings.max_upload_bytes  # pending cleanup or broken job
        active = doc.status in ("queued", "processing")
        if active:
            size += CHUNK_BUDGET
            for row in (total, tenant):
                row.slots += 1
                row.reserved_bytes += size
        else:
            size += int(
                db.execute(
                    select(
                        func.sum(
                            func.length(cast(DocumentChunk.chunk_text, LargeBinary))
                        )
                    ).filter_by(tenant_id=tid, document_id=doc.id)
                ).scalar_one()
                or 0
            )
            tenant.used_bytes += size
        tenant.documents += 1
        db.add(
            Reservation(
                id=doc.id,
                tenant_id=tid,
                storage_key=doc.storage_key,
                charge=size,
                created=doc.created_at,
                state="queued" if active else "stored",
            )
        )
    tenant.initialized = True
    db.flush()


def counters(db, tid, settings):
    if not tid or not tid.strip():
        raise ValueError("Missing tenant.")
    # Management writes lock the company row before any other resources.
    if db.get_bind().dialect.name == "mysql":
        db.scalars(select(Tenant.id).filter_by(id=tid).with_for_update(read=True)).one()
    total = _counter(db, None)
    tenant = _counter(db, tid)
    if not tenant.initialized:
        _bootstrap(db, total, tenant, settings)
    return total, tenant


def _deny(detail, status=429):
    raise HTTPException(status, detail, headers={"Retry-After": "60"})


def locked(db, tid, operation):
    return db.scalars(
        select(Reservation)
        .filter_by(tenant_id=tid, id=operation)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


def check(row, generation, state):
    if (
        row.state != state
        or row.generation != generation
        or not row.expires
        or row.expires <= now()
    ):
        raise ValueError("Stale upload operation.")


def reserve(db, tid, operation, settings: Settings):
    total, tenant = counters(db, tid, settings)
    if not total.initialized:
        # Count pending pre-migration jobs in other companies before the
        # first global slot check. Stored-only companies initialize on demand.
        pending = db.scalars(
            select(Document.tenant_id)
            .where(
                Document.status.in_(("queued", "processing")),
                Document.tenant_id != tid,
            )
            .distinct()
        ).all()
        for other in pending:
            legacy = _counter(db, other)
            if not legacy.initialized:
                _bootstrap(db, total, legacy, settings)
        total.initialized = True
    prior = db.scalars(
        select(Reservation).filter_by(id=operation).with_for_update()
    ).first()
    if prior:
        if prior.tenant_id != tid:
            raise ValueError
        check(prior, 1, "receiving")
        return prior
    settings = settings.company_limits(tid)
    budget = settings.max_upload_bytes + CHUNK_BUDGET
    if total.slots >= settings.global_upload_slots:
        _deny("Upload capacity reached.", 503)
    if (
        tenant.slots >= settings.tenant_upload_slots
        or tenant.uploads >= settings.tenant_daily_uploads
        or tenant.documents >= settings.tenant_document_limit
        or tenant.used_bytes + tenant.reserved_bytes + budget
        > settings.tenant_storage_bytes
    ):
        _deny("Company upload quota reached.")
    if not available(settings, total.reserved_bytes + budget, total.slots):
        _deny("Storage capacity reached.", 503)
    for row in (total, tenant):
        row.slots += 1
        row.reserved_bytes += budget
    tenant.documents += 1
    tenant.uploads += 1
    item = Reservation(
        id=operation,
        tenant_id=tid,
        storage_key=sha256(tid.encode()).hexdigest() + "/" + uuid4().hex,
        created=now(),
        expires=now() + LEASE,
        state="receiving",
        charge=budget,
    )
    db.add(item)
    db.flush()
    return item


def metadata(db, tid, operation, key):
    settings = get_settings().company_limits(tid)
    _, tenant = counters(db, tid, settings)
    if tenant.documents >= settings.tenant_document_limit:
        _deny("Company document quota reached.")
    tenant.documents += 1
    db.add(
        Reservation(
            id=operation,
            tenant_id=tid,
            storage_key=key,
            created=now(),
            charge=0,
            state="stored",
        )
    )


def charge_query(db, tid):
    # Both routes consume one daily attempt before embedding or model work.
    # Server-side retries never re-enter admission.
    try:
        counter = _counter(db, tid)
        if counter.queries >= get_settings().company_limits(tid).tenant_daily_queries:
            logging.warning("query_admission_rejected")
            _deny("Company query quota reached.")
        counter.queries += 1
        db.get_transaction().commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise HTTPException(503, "Query admission unavailable.") from None


def _settle(total, tenant, item, actual=None):
    if item.state == "released":
        return
    if item.state == "stored":
        tenant.used_bytes -= item.charge
    else:
        for row in (total, tenant):
            row.reserved_bytes -= item.charge
            row.slots -= 1
    item.expires = None
    item.generation += 1
    if actual is None:
        tenant.documents -= 1
        item.state = "released"
    else:
        if actual > item.charge:
            raise ValueError("Reservation exceeded.")
        tenant.used_bytes += actual
        item.charge = actual
        item.state = "stored"


def abandon(db, tid, operation, settings, *, expired_only=False, untouched=False):
    total, tenant = counters(db, tid, settings)
    item = locked(db, tid, operation)
    if item.state != "receiving" or (expired_only and item.expires > now()):
        return False
    # A locking read on the primary resolves a lost COMMIT acknowledgement.
    if db.scalars(
        select(Document.id)
        .filter_by(tenant_id=tid, storage_key=item.storage_key)
        .with_for_update()
    ).first():
        raise ValueError("Upload outcome unresolved.")
    if not untouched:
        try:
            original_size(settings.upload_dir, tid, item.storage_key)
        except FileNotFoundError:
            pass
        else:
            remove_original(settings.upload_dir, tid, item.storage_key)
    _settle(total, tenant, item)
    return True


def settle_job(db, job, settings, actual=None):
    total, tenant = counters(db, job.tenant_id, settings)
    item = locked(db, job.tenant_id, job.document_id)
    if item.generation != job.generation:
        raise ValueError("Stale generation.")
    if item.storage_key != job.storage_key:
        raise ValueError("Storage key mismatch.")
    if actual is not None:
        check(item, job.generation, "processing")
    _settle(total, tenant, item, actual)


def reclaim_expired(sessions, settings):
    """Bound maintenance work per poll. Never reclaim queued or claimed jobs."""
    with sessions() as db:
        expired = db.execute(
            select(Reservation.tenant_id, Reservation.id)
            .where(
                Reservation.state == "receiving",
                Reservation.expires <= now(),
            )
            .order_by(Reservation.expires)
            .limit(64)
        ).all()
    for tid, operation in expired:
        with sessions.begin() as db:
            abandon(db, tid, operation, settings, expired_only=True)
