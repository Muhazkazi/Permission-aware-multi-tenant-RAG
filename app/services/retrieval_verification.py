"""Independent authorization of ranked point IDs in the post-search SQL snapshot."""

from collections.abc import Callable

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session, selectinload

from app.core.classification import Classification
from app.db.models import (
    Document,
    DocumentChunk,
    DocumentPermission,
    DocumentUserPermission,
    Role,
    Tenant,
    User,
    UserRole,
)
from app.db.models.document import DocumentStatus
from app.schemas.retrieval import SearchHit


def _can_read(
    doc: Document, tenant_id: str, user_id: str, active: bool, role_ids: set[str]
) -> bool:
    if not active or doc.tenant_id != tenant_id or doc.status != DocumentStatus.READY:
        return False
    if doc.classification == Classification.PUBLIC:
        return True
    if doc.classification == Classification.INTERNAL:
        if role_ids:
            return True
    elif doc.classification == Classification.CONFIDENTIAL:
        if doc.owner_user_id == user_id:
            return True
    else:
        return False
    return any(
        grant.permission == "read" and grant.user_id == user_id
        for grant in doc.user_permissions
    ) or any(
        grant.permission == "read" and grant.role_id in role_ids
        for grant in doc.permissions
    )


def verify_hits(
    session: Session,
    tenant_id: str,
    user_id: str,
    signed_roles: set[str],
    ranked: list[tuple[str, float]],
    report_drop: Callable[[str, str, str | None], None],
) -> list[SearchHit]:
    if not ranked:
        return []
    active = (
        session.scalar(
            select(User.is_active)
            .join(User.tenant)
            .where(
                Tenant.is_active.is_(True),
                User.tenant_id == tenant_id,
                User.id == user_id,
            )
        )
        is True
    )
    role_ids = signed_roles.intersection(
        session.scalars(
            select(Role.id)
            .select_from(UserRole)
            .join(UserRole.role)
            .where(UserRole.tenant_id == tenant_id, UserRole.user_id == user_id)
        )
    )
    # Resolve point IDs through the tenant's registry, without selecting chunk text.
    records = session.execute(
        select(DocumentChunk.qdrant_point_id, DocumentChunk.id, Document)
        .join(DocumentChunk.document)
        .where(
            DocumentChunk.tenant_id == tenant_id,
            DocumentChunk.qdrant_point_id.in_([pid for pid, _ in ranked]),
        )
        .options(
            selectinload(
                Document.permissions.and_(DocumentPermission.role_id.in_(role_ids))
            ),
            selectinload(
                Document.user_permissions.and_(
                    DocumentUserPermission.user_id == user_id
                )
            ),
        )
    )
    candidates = {pid: (chunk_id, doc) for pid, chunk_id, doc in records}
    approved = []
    for pid, score in ranked:
        candidate = candidates.get(pid)
        if candidate is None:
            report_drop("unknown_or_outside_tenant", pid, None)
            continue
        chunk_id, doc = candidate
        if not _can_read(doc, tenant_id, user_id, active, role_ids):
            report_drop("access_denied", pid, chunk_id)
            continue
        approved.append((pid, chunk_id, doc, score))

    if not approved:
        return []
    chunks = {
        chunk.id: chunk
        for chunk in session.scalars(
            select(DocumentChunk).where(
                DocumentChunk.tenant_id == tenant_id,
                tuple_(DocumentChunk.id, DocumentChunk.document_id).in_(
                    [(cid, doc.id) for _, cid, doc, _ in approved]
                ),
            )
        )
    }
    hits = []
    for pid, cid, doc, score in approved:
        chunk = chunks.get(cid)
        if chunk is None or chunk.qdrant_point_id != pid or chunk.chunk_text is None:
            report_drop("chunk_unavailable", pid, cid)
            continue
        hits.append(
            SearchHit(
                chunk_id=cid,
                document_id=doc.id,
                chunk_index=chunk.chunk_index,
                chunk_text=chunk.chunk_text,
                score=score,
                document_name=doc.name,
                classification=doc.classification,
                content_type=doc.content_type,
            )
        )
    return hits
