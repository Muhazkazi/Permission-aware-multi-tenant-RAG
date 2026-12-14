"""Offline company portability, closure and retention. Never run in an API process."""

import argparse
import getpass
import json
import os
import re
import tempfile
from datetime import date, timedelta, timezone
from pathlib import Path
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile

from qdrant_client import models as qm
from sqlalchemy import delete, func, select, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.db import models as m
from app.db.session import create_database_engine, create_session_factory
from app.services.auth_limits import backend
from app.services.auth_sessions import digest, now, revoke_sessions
from app.services.management import company_transaction
from app.services.private_storage import (
    original_size,
    read_original,
    remove_original,
    tenant_directory,
)
from app.services.vector_store import document_filter, equals, get_vector_store

# Explicit fields only. Never serialize whole ORM objects, credentials, arbitrary
# vector payloads or expiring login artifacts.
TABLES = {
    m.User: "id email is_active totp_enabled created_at",
    m.Role: "id name description",
    m.UserRole: "user_id role_id",
    m.DocumentPermission: "document_id role_id permission",
    m.DocumentUserPermission: "document_id user_id permission",
    m.DocumentApproval: "document_id requester_id kind value expires_at",
    m.Invitation: "id email expires_at first_admin",
    m.SSOProvider: "provider domain directory_id",
    m.SSOIdentity: "provider user_id",
    m.SSOPolicy: "break_glass_id",
    m.Counter: "day uploads queries slots documents used_bytes reserved_bytes",
    m.Reservation: "id state created charge",
    m.LoginSession: "user_id expires_at revoked mfa_verified",
    m.AdminAuditLog: "id actor action target self_grant_reason created_at",
    m.SecurityAlert: "id request_id user_id point_id chunk_id reason created_at",
    m.AIUsage: (
        "id user_id model external outcome attempts "
        "prompt_tokens completion_tokens estimated created_at"
    ),
    m.RetrievalAuditLog: (
        "id user_id query_hash outcome retrieved_chunk_ids details_json created_at"
    ),
    m.Feedback: "id user_id request_id kind vote reason comment status created_at",
}


def line(record):
    return (json.dumps(record, default=str, ensure_ascii=False) + "\n").encode()


def export_tables(archive, scope, settings, stamp):
    tid = scope.tenant.id
    for model, names in TABLES.items():
        fields = [getattr(model, k) for k in names.split()]
        stmt = select(*fields).where(model.tenant_id == tid)
        if model is m.Feedback:
            stmt = stmt.where(
                model.created_at
                >= stamp - timedelta(days=settings.feedback_retention_days)
            )
        with archive.open(model.__tablename__ + ".jsonl", "w", force_zip64=True) as out:
            for row in scope.db.execute(
                stmt.execution_options(yield_per=128)
            ).mappings():
                out.write(line(dict(row)))

    audit = m.RetrievalAuditLog
    query = m.RetainedQuery
    stmt = (
        select(audit.id, func.coalesce(query.content, audit.query_text))
        .outerjoin(
            query,
            (query.request_id == audit.id)
            & (query.tenant_id == tid)
            & (query.user_id == audit.user_id),
        )
        .where(
            audit.tenant_id == tid,
            audit.created_at >= stamp - timedelta(days=settings.query_retention_days),
        )
    )
    with archive.open("queries.jsonl", "w", force_zip64=True) as out:
        for rid, content in scope.db.execute(stmt.execution_options(yield_per=128)):
            if content is not None:
                out.write(line(dict(request_id=rid, content=content)))


def export_documents(archive, scope, settings, store):
    tid = scope.tenant.id
    target = store.active(scope.db)
    docs = select(m.Document).where(
        m.Document.tenant_id == tid, m.Document.status == "ready"
    )
    # An operator exports the whole company's ready corpus. No similarity
    # search. Inventory only registered points of this exact ready document.
    for index, doc in enumerate(scope.db.scalars(docs)):
        prefix = f"documents/{index}/"
        metadata = dict(
            id=doc.id,
            name=doc.name,
            classification=doc.classification,
            owner_user_id=doc.owner_user_id,
            content_type=doc.content_type,
            created_at=doc.created_at,
            metadata=doc.metadata_json,
        )
        archive.writestr(prefix + "metadata.json", line(metadata))
        if not doc.storage_key.startswith(("pending/", "scale/")):
            archive.writestr(
                prefix + "original",
                read_original(settings.upload_dir, tid, doc.storage_key, 32 * 1024**2),
            )
        expected = {}
        with archive.open(prefix + "chunks.jsonl", "w", force_zip64=True) as out:
            for chunk in scope.db.scalars(
                select(m.DocumentChunk).filter_by(tenant_id=tid, document_id=doc.id)
            ):
                expected[chunk.qdrant_point_id] = chunk.id
                out.write(
                    line(
                        dict(
                            id=chunk.id,
                            index=chunk.chunk_index,
                            text=chunk.chunk_text,
                            point_id=chunk.qdrant_point_id,
                        )
                    )
                )
        if not expected:
            continue
        selector = document_filter(tid, doc.id)
        selector.must.append(equals("status", "ready"))
        offset = None
        with archive.open(prefix + "vectors.jsonl", "w", force_zip64=True) as out:
            while True:
                points, offset = target.client.scroll(
                    target.collection,
                    scroll_filter=selector,
                    limit=64,
                    offset=offset,
                    with_vectors=True,
                    with_payload=["tenant_id", "document_id", "chunk_id", "status"],
                )
                for point in points:
                    pid = str(point.id)
                    if (
                        point.payload.get("tenant_id") != tid
                        or point.payload.get("document_id") != doc.id
                        or point.payload.get("status") != "ready"
                        or pid not in expected
                        or point.payload.get("chunk_id") != expected.pop(pid)
                        or point.vector is None
                    ):
                        raise ValueError("Vector registry mismatch.")
                    out.write(line(dict(point_id=pid, vector=point.vector)))
                if offset is None:
                    break
        if expected:
            raise ValueError("Incomplete index.")


def export_company(sessions, tid, actor, settings, store, path):
    # A failed audit or incomplete archive cannot create a published filename.
    # Link instead of replacing a pre-existing export or following a symlink.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        with sessions() as db, company_transaction(db, tid, actor) as scope:
            tenant = scope.tenant
            stamp = now()
            if db.scalar(
                select(m.Document.id)
                .filter(
                    m.Document.tenant_id == tenant.id,
                    m.Document.status.in_(("queued", "processing")),
                )
                .limit(1)
            ):
                raise ValueError("Drain pending uploads first.")
            with ZipFile(temp, "w", compression=ZIP_DEFLATED) as archive:
                archive.writestr(
                    "company.json",
                    line(
                        dict(
                            id=tenant.id,
                            name=tenant.name,
                            slug=tenant.slug,
                            active=tenant.is_active,
                            require_admin_mfa=tenant.require_admin_mfa,
                            allow_external_ai=tenant.allow_external_ai,
                            exported_at_utc=stamp,
                            collection=store.active(db).collection,
                            backup_target_days=settings.backup_retention_days,
                            exclusions=(
                                "Credentials, transient caches, deleted "
                                "and failed content, backups and expired text."
                            ),
                        )
                    ),
                )
                export_tables(archive, scope, settings, stamp)
                export_documents(archive, scope, settings, store)
            scope.record("privacy.export_authorized", tenant.id)
        os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def remove_vectors(db, store, tid):
    # A shared lock pins the collection list against reindex cutover without
    # requiring the privacy operator to have write access to vector_index.
    state = db.get(m.VectorIndex, 1, with_for_update={"read": True})
    if state and state.base != store.collection:
        raise ValueError("Unexpected vector store.")
    names = {c.name for c in store.client.get_collections().collections}
    live = state.active if state and state.active else store.collection
    if live not in names and db.scalar(
        select(m.DocumentChunk.id).filter_by(tenant_id=tid).limit(1)
    ):
        raise ValueError("Live collection missing.")
    owned = {store.collection}
    if state:
        owned.update({state.active, state.building} - {None})
    owned.update(n for n in names if re.fullmatch("minilm_[0-9a-f]{32}", n))
    selector = qm.Filter(must=[equals("tenant_id", tid)])
    for name in owned.intersection(names):
        store.client.delete(
            name, points_selector=qm.FilterSelector(filter=selector), wait=True
        )
        if store.client.count(name, count_filter=selector, exact=True).count:
            raise RuntimeError("Vector removal incomplete.")


def remove_files(root, tid):
    namespace = digest(tid)
    if not root.is_dir():
        raise ValueError("Originals mount missing.")
    try:
        with tenant_directory(root, namespace, create=False) as fd:
            directory = root / namespace if fd is None else fd
            for leaf in os.listdir(directory):
                key = namespace + "/" + leaf
                original_size(root, tid, key)  # Validates key and rejects links.
                remove_original(root, tid, key)
            if os.listdir(directory):
                raise RuntimeError("Files remain.")
    except FileNotFoundError:
        # Only absence of the entire namespace is an idempotent retry.
        if os.path.lexists(root / namespace):
            raise


def remove_cache(cache, tenant):
    for pattern in (
        *(
            f"rag:auth:{group}:account:{digest(tenant.slug.casefold())}:*"
            for group in ("login", "reset", "invite")
        ),
        "rag:auth:invite-issuer:account:" + digest(tenant.id.casefold()) + ":*",
        "__Host-rag-oidc:" + digest(tenant.id) + ":*",
        "__Host-rag-finish:" + digest(tenant.id) + ":*",
    ):
        for key in cache.scan_iter(match=pattern, count=128):
            cache.delete(key)
        if next(cache.scan_iter(match=pattern), None) is not None:
            raise RuntimeError("Cache removal incomplete.")


def scrub_sql(scope):
    db = scope.db
    tenant = scope.tenant
    tid = tenant.id
    total = db.get(m.Counter, "global", with_for_update=True)
    company = db.get(m.Counter, "t:" + tid, with_for_update=True)
    if company and (company.slots or company.reserved_bytes):
        if not total:
            raise RuntimeError("Missing global counter.")
        total.slots -= company.slots
        total.reserved_bytes -= company.reserved_bytes
        db.flush()
    # Foreign keys cascade refresh credentials. Immutable evidence retains
    # only the minimum pseudonymous user anchors required for referential integrity.
    for model in (
        m.LoginSession,
        m.SSOPolicy,
        m.SSOIdentity,
        m.SSOProvider,
        m.Invitation,
        m.RetainedQuery,
        m.Feedback,
        m.DocumentApproval,
        m.DocumentPermission,
        m.DocumentUserPermission,
        m.DocumentChunk,
        m.Document,
        m.Reservation,
        m.Counter,
        m.UserRole,
        m.Role,
    ):
        db.execute(delete(model).where(model.tenant_id == tid))
    referenced = (
        select(m.RetrievalAuditLog.user_id)
        .filter_by(tenant_id=tid)
        .union(select(m.SecurityAlert.user_id).filter_by(tenant_id=tid))
    )
    db.execute(
        delete(m.User)
        .where(m.User.tenant_id == tid, m.User.id.not_in(referenced))
        .execution_options(synchronize_session=False)
    )
    for user in db.scalars(select(m.User).filter_by(tenant_id=tid)):
        user.email = digest(user.id) + "@closed.invalid"
        user.password_hash = "!"
        user.is_active = user.totp_enabled = False
        user.totp_secret = user.recovery_hashes = user.totp_counter = None
        user.reset_digest = user.reset_expires = None
    tenant.name = tenant.slug = "closed-" + digest(tid)[:40]
    tenant.allow_external_ai = tenant.is_active = False
    tenant.closure_state = "closed"
    scope.record("privacy.closed", tid)


def close_company(sessions, tid, actor, settings, store, cache):
    with sessions() as db, company_transaction(db, tid, actor, closure=True) as scope:
        tid = scope.tenant.id
        if scope.tenant.closure_state == "closed":
            return
        scope.tenant.closure_state = "closing"
        scope.tenant.is_active = False
        revoke_sessions(db, tid)
        scope.record("privacy.closing", tid)
    # Commit the fence before any external operation. Failures leave a
    # permanently inaccessible company and another run repeats each cleanup.
    with sessions() as db, company_transaction(db, tid, actor, closure=True) as scope:
        if scope.tenant.closure_state == "closed":
            return
        remove_vectors(db, store, tid)
        remove_files(settings.upload_dir, tid)
        remove_cache(cache, scope.tenant)
        scrub_sql(scope)


def retention(sessions, tid, actor, settings, *, apply=False):
    stamp = now()
    counts = {}
    with sessions() as db, company_transaction(db, tid, actor, closure=True) as scope:
        tid = scope.tenant.id
        for model, days in (
            (m.RetainedQuery, settings.query_retention_days),
            (m.Feedback, settings.feedback_retention_days),
        ):
            match = (
                model.tenant_id == tid,
                model.created_at < stamp - timedelta(days=days),
            )
            if apply:
                counts[model.__tablename__] = db.execute(
                    delete(model).where(*match)
                ).rowcount
            else:
                counts[model.__tablename__] = db.scalar(
                    select(func.count()).select_from(model).where(*match)
                )
        # Report only. No mutation privileges on any evidence table.
        for audit in (m.RetrievalAuditLog, m.AdminAuditLog, m.SecurityAlert, m.AIUsage):
            counts[audit.__tablename__ + "_review"] = db.scalar(
                select(func.count())
                .select_from(audit)
                .where(
                    audit.tenant_id == tid,
                    audit.created_at
                    < stamp - timedelta(days=settings.audit_retention_days),
                )
            )
        counts["legacy_text_review"] = db.scalar(
            select(func.count())
            .select_from(m.RetrievalAuditLog)
            .where(
                m.RetrievalAuditLog.tenant_id == tid,
                m.RetrievalAuditLog.query_text.is_not(None),
                m.RetrievalAuditLog.created_at
                < stamp - timedelta(days=settings.query_retention_days),
            )
        )
        scope.record("privacy.expire" if apply else "privacy.dry_run", tid)
    return counts


def expire_logs(directory, days, *, apply=False):
    # Only completed UTC rotations from a dedicated, operator-owned directory.
    cutoff = now() - timedelta(days=days)
    count = 0
    if (
        not directory.is_absolute()
        or directory.resolve() != directory
        or directory == Path(directory.anchor)
    ):
        raise ValueError("Unsafe log directory.")
    for path in directory.iterdir():
        match = re.fullmatch(r"rag-(\d{4}-\d\d-\d\d)\.jsonl", path.name)
        if (
            not match
            or path.is_symlink()
            or not path.is_file()
            or date.fromisoformat(match[1]) >= cutoff.date()
            or path.stat().st_mtime >= cutoff.replace(tzinfo=timezone.utc).timestamp()
        ):
            continue
        if apply:
            path.unlink()
        count += 1
    return count


def operator_sessions(runtime_url, operator_url):
    runtime, operator = make_url(runtime_url), make_url(operator_url)
    if (
        runtime.drivername != "mysql+pymysql"
        or operator.drivername != runtime.drivername
        or operator.username in (None, "", "root", runtime.username)
        or not operator.password
        or not operator.database
        or (operator.host, operator.port, operator.database)
        != (runtime.host, runtime.port, runtime.database)
        or operator.query != runtime.query
    ):
        raise ValueError(
            "A separate operator identity on the same database is required."
        )
    engine = create_database_engine(operator)
    with engine.connect() as conn:
        if (
            conn.scalar(text("SELECT SUBSTRING_INDEX(CURRENT_USER(), '@', 1)"))
            != operator.username
        ):
            raise ValueError("Unexpected effective operator.")
    return create_session_factory(engine)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="job", required=True)
    for name in ("export", "close", "retention", "logs"):
        cmd = commands.add_parser(name)
        if name == "logs":
            cmd.add_argument("--directory", required=True, type=Path)
        else:
            cmd.add_argument("--tenant", required=True, type=UUID)
        if name == "export":
            cmd.add_argument("--output", required=True, type=Path)
        elif name == "close":
            cmd.add_argument("--confirm", required=True, type=UUID)
        else:
            cmd.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.job == "close" and args.tenant != args.confirm:
        parser.error("Closure confirmation does not match.")
    settings = get_settings()
    actor = "operator:" + getpass.getuser()
    tid = str(args.tenant) if args.job != "logs" else None
    event = dict(
        job=args.job, tenant_id=tid, actor=actor, apply=getattr(args, "apply", True)
    )
    print(json.dumps(dict(event, status="started", utc=now().isoformat())), flush=True)
    try:
        sessions = operator_sessions(
            settings.database_url, os.environ["PRIVACY_DATABASE_URL"]
        )
        if args.job == "retention":
            event["counts"] = retention(
                sessions, tid, actor, settings, apply=args.apply
            )
        elif args.job == "logs":
            event["files"] = expire_logs(
                args.directory,
                settings.operational_log_retention_days,
                apply=args.apply,
            )
        elif args.job == "export":
            export_company(
                sessions, tid, actor, settings, get_vector_store(), args.output
            )
        else:
            close_company(sessions, tid, actor, settings, get_vector_store(), backend())
    except Exception:
        parser.exit(
            1, json.dumps(dict(event, status="failed", utc=now().isoformat())) + "\n"
        )
    print(json.dumps(dict(event, status="completed", utc=now().isoformat())))


if __name__ == "__main__":
    main()
