"""Tenant-scoped document metadata and access helpers."""

from uuid import uuid4

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.classification import Classification
from app.core.principal import AuthenticatedPrincipal
from app.db.models import Document, DocumentPermission, DocumentUserPermission
from app.db.models.document import DocumentStatus
from app.services.auth_sessions import now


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
    document = Document(
        id=upload_id,
        status=DocumentStatus.QUEUED if upload_id else DocumentStatus.READY,
        work_at=now() if upload_id else None,
        tenant_id=principal.tenant_id,
        owner_user_id=principal.user.id,
        name=name,
        classification=classification,
        content_type=content_type,
        storage_key=storage_key or f"pending/{uuid4()}",
    )
    session.add(document)
    session.flush()
    session.refresh(document)
    return document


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


def _document_access_condition(principal: AuthenticatedPrincipal):
    """Evaluate classification and additive grants inside the caller's tenant."""

    visibility = or_(
        exists().where(
            DocumentUserPermission.tenant_id == principal.tenant_id,
            DocumentUserPermission.document_id == Document.id,
            DocumentUserPermission.user_id == principal.user.id,
            DocumentUserPermission.permission == "read",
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

    role_permission_exists = exists().where(
        DocumentPermission.tenant_id == principal.tenant_id,
        DocumentPermission.document_id == Document.id,
        DocumentPermission.role_id.in_(role_ids),
        DocumentPermission.permission == "read",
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
