"""Tenant-scoped document metadata and access helpers."""

import json
from dataclasses import dataclass
from uuid import uuid4

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.classification import Classification
from app.core.principal import AuthenticatedPrincipal
from app.db.models import Document, DocumentPermission, DocumentUserPermission, User
from app.db.models.document import DocumentStatus
from app.schemas.document_management import BrowseDocuments, DocumentPage, DocumentRow
from app.schemas.documents import DocumentResponse
from app.services.auth_sessions import now
from app.services.quota import metadata


class DocumentServiceError(RuntimeError):
    """Raised when a document operation cannot complete safely."""


class DocumentNotFoundError(DocumentServiceError):
    """Raised for a missing or inaccessible document without revealing why."""


def create_document_metadata(
    session: Session,
    principal: AuthenticatedPrincipal,
    *,
    name: str,
    content_type: str | None,
    storage_key: str | None = None,
    upload_id: str | None = None,
    classification: Classification = Classification.CONFIDENTIAL,
) -> Document:
    """Stage metadata in the caller's transaction and load database defaults."""

    _validate_principal_scope(principal)
    operation = upload_id or str(uuid4())
    key = storage_key or f"pending/{uuid4()}"
    if not upload_id:
        metadata(session, principal.tenant_id, operation, key)
    document = Document(
        id=operation,
        status=DocumentStatus.QUEUED if upload_id else DocumentStatus.READY,
        work_at=now() if upload_id else None,
        tenant_id=principal.tenant_id,
        owner_user_id=principal.user.id,
        name=name,
        classification=classification,
        content_type=content_type,
        storage_key=key,
    )
    session.add(document)
    session.flush()
    session.refresh(document)
    return document


@dataclass(frozen=True, slots=True)
class ReadyDocument:
    """An ID authorized by the current SQL snapshot. Load ACLs only for repair."""

    id: str
    tenant_id: str
    session: Session
    status = DocumentStatus.READY

    def for_repair(self) -> Document:
        return self.session.scalars(
            select(Document).filter_by(
                id=self.id, tenant_id=self.tenant_id, status=self.status
            )
        ).one()


def search_page(
    session: Session, principal: AuthenticatedPrincipal, after: str | None, limit: int
) -> tuple[list[ReadyDocument], str | None]:
    _validate_principal_scope(principal)
    tid = principal.tenant_id
    stmt = select(Document.id).where(
        Document.tenant_id == tid,
        Document.status == DocumentStatus.READY,
        _document_access_condition(principal),
    )
    if after is not None:
        # Avoid a storage-key index scan plus a filesort on each continuation.
        stmt = stmt.where(Document.id > after).with_hint(
            Document, "FORCE INDEX (uq_documents_tenant_id_id)", "mysql"
        )
    stmt = stmt.order_by(Document.id).limit(limit)
    if session.get_bind().dialect.name == "mysql":
        # One bounded JSON value saves thousands of PyMySQL row decodes.
        # Compute the cursor in the database's collation, independent of JSON order.
        page = stmt.subquery()
        data, last = session.execute(
            select(func.json_arrayagg(page.c.id), func.max(page.c.id))
        ).one()
        ids = json.loads(data) if data else []
    else:
        ids = session.scalars(stmt).all()
        last = ids[-1] if ids else None
    cursor = last if len(ids) == limit else None
    return [ReadyDocument(i, tid, session) for i in ids], cursor


def list_accessible_documents(
    session: Session,
    principal: AuthenticatedPrincipal,
    *,
    limit: int | None = None,
    offset: int = 0,
) -> list[Document]:
    """List tenant documents accessible by classification or read grant."""

    _validate_principal_scope(principal)
    try:
        return list(
            session.scalars(
                select(Document)
                .where(
                    Document.tenant_id == principal.tenant_id,
                    Document.status == DocumentStatus.READY,
                    _document_access_condition(principal),
                )
                .order_by(Document.created_at.desc(), Document.id.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
    except SQLAlchemyError as error:
        raise DocumentServiceError("Unable to list documents.") from error


def get_accessible_document(
    session: Session, principal: AuthenticatedPrincipal, document_id: str
) -> Document:
    """Return one authorized document or a tenant-safe not-found result."""

    _validate_principal_scope(principal)
    try:
        document = session.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.tenant_id == principal.tenant_id,
                Document.status == DocumentStatus.READY,
                _document_access_condition(principal),
            )
        )
    except SQLAlchemyError as error:
        raise DocumentServiceError("Unable to read document.") from error

    if document is None:
        raise DocumentNotFoundError("Document not found.")
    return document


def list_document_metadata(
    session: Session, principal: AuthenticatedPrincipal, limit: int, offset: int
):
    """Return tenant metadata with the ordinary read predicate for an admin."""
    _validate_principal_scope(principal)
    if "admin" not in principal.role_names:
        raise DocumentServiceError("Insufficient access.")
    return session.execute(
        select(
            Document,
            and_(
                Document.status == DocumentStatus.READY,
                _document_access_condition(principal),
            ),
        )
        .where(
            Document.tenant_id == principal.tenant_id,
            Document.status != DocumentStatus.DELETED,
        )
        .order_by(Document.created_at.desc(), Document.id.desc())
        .limit(limit)
        .offset(offset)
    )


def browse_documents(
    db: Session,
    principal: AuthenticatedPrincipal,
    options: BrowseDocuments,
    max_upload_bytes: int,
) -> DocumentPage:
    """Apply the visibility predicate to both counts and rows, before pagination."""
    admin = "admin" in principal.role_names
    readable = and_(
        Document.status == DocumentStatus.READY,
        _document_access_condition(principal),
    )
    query = (
        select(Document, User.email, readable)
        .join(Document.owner)
        .where(
            Document.tenant_id == principal.tenant_id,
            User.tenant_id == principal.tenant_id,
            Document.status != DocumentStatus.DELETED,
        )
    )
    if not admin:
        query = query.where(or_(Document.owner_user_id == principal.user.id, readable))
    if options.classification:
        query = query.where(Document.classification == options.classification)
    if options.status:
        query = query.where(Document.status == options.status)
    if options.search:
        query = query.where(
            or_(
                Document.name.icontains(options.search, autoescape=True),
                User.email.icontains(options.search, autoescape=True),
            )
        )
    order = {
        "name": func.lower(Document.name),
        "classification": Document.classification,
        "owner": func.lower(User.email),
        "status": Document.status,
        "updated": Document.updated_at,
    }[options.sort]
    total = db.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
    rows = db.execute(
        query.order_by(
            order.desc() if options.direction == "desc" else order, Document.id
        )
        .limit(options.limit)
        .offset(options.offset)
    )
    return DocumentPage(
        items=[
            DocumentRow(
                **DocumentResponse.from_document(doc).model_dump(),
                owner=email,
                can_manage=admin or doc.owner_user_id == principal.user.id,
                can_read=allowed,
            )
            for doc, email, allowed in rows
        ],
        total=total,
        can_upload=True,
        max_upload_bytes=max_upload_bytes,
    )


def _document_access_condition(principal: AuthenticatedPrincipal):
    """Evaluate classification and additive grants inside the caller's tenant."""

    visibility = or_(
        Document.id.in_(
            select(DocumentUserPermission.document_id).where(
                DocumentUserPermission.tenant_id == principal.tenant_id,
                DocumentUserPermission.user_id == principal.user.id,
                DocumentUserPermission.permission == "read",
            )
        ),
        Document.classification == Classification.PUBLIC,
        and_(
            Document.classification == Classification.CONFIDENTIAL,
            Document.owner_user_id == principal.user.id,
        ),
    )
    role_ids = [
        role.id for role in principal.roles if role.tenant_id == principal.tenant_id
    ]
    if not role_ids:
        return visibility

    role_permission_exists = Document.id.in_(
        select(DocumentPermission.document_id).where(
            DocumentPermission.tenant_id == principal.tenant_id,
            DocumentPermission.role_id.in_(role_ids),
            DocumentPermission.permission == "read",
        )
    )
    return or_(
        visibility,
        Document.classification == Classification.INTERNAL,
        role_permission_exists,
    )


def _validate_principal_scope(principal: AuthenticatedPrincipal) -> None:
    """Defensively reject an inconsistent principal before a data operation."""

    if principal.user.tenant_id != principal.tenant_id:
        raise DocumentServiceError("Unable to determine tenant scope.")
    if any(role.tenant_id != principal.tenant_id for role in principal.roles):
        raise DocumentServiceError("Unable to determine tenant scope.")
