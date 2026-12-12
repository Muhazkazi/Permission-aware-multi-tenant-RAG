"""Tenant-scoped metadata and read-grant administration."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_verified_claims
from app.core.config import get_settings
from app.core.tokens import AccessTokenClaims
from app.db.models import Document
from app.db.models.document import DocumentStatus
from app.db.session import get_db_session
from app.schemas.document_management import (
    AccessChange,
    AccessImpact,
    AdminDocument,
    BrowseDocuments,
    ChangeResult,
    ClassificationChange,
    Confirmation,
    DocumentPage,
    GrantView,
    LifecycleView,
    ProposedChange,
    Recipient,
    RecipientKind,
    RecipientSearch,
    RenameDocument,
)
from app.schemas.documents import DocumentResponse
from app.services.document_impact import check_preview, preview
from app.services.document_management import (
    finish_sync,
    manage_document,
    management_scope,
    status_document,
)
from app.services.document_service import browse_documents, list_document_metadata
from app.services.management import ManagementError
from app.services.vector_store import VectorStore, get_vector_store

router = APIRouter(tags=["document management"])
Claims = Annotated[AccessTokenClaims, Depends(get_verified_claims)]
DB = Annotated[Session, Depends(get_db_session)]
Store = Annotated[VectorStore, Depends(get_vector_store)]
Version = Annotated[str | None, Header(alias="X-Access-Version", max_length=64)]


@router.post("/documents/browse")
def browse(
    options: BrowseDocuments, claims: Claims, db: DB, response: Response
) -> DocumentPage:
    """Keep search terms out of URLs and access logs."""
    response.headers["Cache-Control"] = "no-store"
    with management_scope(db, claims) as (scope, principal):
        result = browse_documents(
            db, principal, options, get_settings().max_upload_bytes
        )
        if "admin" in principal.role_names:
            scope.record("document.list", scope.tenant.id)
        return result


@router.post("/documents/{document_id}/recipients")
def recipients(
    document_id: str,
    options: RecipientSearch,
    claims: Claims,
    db: DB,
    response: Response,
) -> list[Recipient]:
    response.headers["Cache-Control"] = "no-store"
    with manage_document(db, claims, document_id) as manager:
        manager.scope.record("document.recipients", manager.doc.id)
        return manager.recipients(options)


@router.post("/documents/{document_id}/impact")
def access_impact(
    document_id: str, change: ProposedChange, claims: Claims, db: DB, response: Response
) -> AccessImpact:
    response.headers["Cache-Control"] = "no-store"
    with manage_document(db, claims, document_id) as manager:
        return preview(manager, change)


def _lifecycle(doc: Document) -> LifecycleView:
    return LifecycleView(
        document_id=doc.id,
        status=doc.status,
        cleanup_pending=doc.status in (DocumentStatus.DELETED, DocumentStatus.FAILED)
        and doc.work_at is not None,
    )


@router.get("/documents/{document_id}/status")
def document_status(
    document_id: str, claims: Claims, db: DB, response: Response
) -> LifecycleView:
    response.headers["Cache-Control"] = "no-store"
    return _lifecycle(status_document(db, claims, document_id))


@router.delete("/documents/{document_id}", status_code=202)
def delete_document(
    document_id: str, claims: Claims, db: DB, version: Version = None
) -> LifecycleView:
    """Commit the tombstone and durable cleanup request before returning."""
    with manage_document(db, claims, document_id, include_deleted=True) as manager:
        check_preview(manager, version, kind="delete", value="")
        manager.mark_deleted()
        return _lifecycle(manager.doc)


@router.get("/admin/documents")
def admin_documents(
    claims: Claims,
    db: DB,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AdminDocument]:
    with management_scope(db, claims) as (scope, principal):
        if "admin" not in principal.role_names:
            raise ManagementError(403, "Administrator required.")
        rows = list_document_metadata(db, principal, limit, offset)
        scope.record("document.list", scope.tenant.id)
        return [
            AdminDocument(
                **DocumentResponse.from_document(doc).model_dump(),
                owner_user_id=doc.owner_user_id,
                can_read=readable,
                sync_pending=doc.acl_sync_pending,
            )
            for doc, readable in rows
        ]


@router.get("/documents/{document_id}/grants")
def grants(
    document_id: str, claims: Claims, db: DB, store: Store, response: Response
) -> GrantView:
    response.headers["Cache-Control"] = "no-store"
    with manage_document(db, claims, document_id) as manager:
        result = manager.grants()
    return finish_sync(db, store, claims.tenant_id, result)


@router.patch("/documents/{document_id}")
def rename(
    document_id: str, data: RenameDocument, claims: Claims, db: DB
) -> DocumentResponse:
    with manage_document(db, claims, document_id) as manager:
        manager.rename(data.name)
        db.flush()
        return DocumentResponse.from_document(manager.doc)


def _edit(
    document_id: str,
    claims: Claims,
    db: DB,
    store: Store,
    response: Response,
    kind: str,
    value: str,
    options: AccessChange,
    version: str | None,
    *,
    revoke: bool = False,
) -> ChangeResult:
    with manage_document(db, claims, document_id) as manager:
        check_preview(manager, version, kind=kind, value=value, revoke=revoke)
        approval_id = manager.change(kind, value, options, revoke=revoke)
        result = ChangeResult(
            document_id=manager.doc.id,
            sync_pending=manager.doc.acl_sync_pending,
            approval_id=approval_id,
        )
    if approval_id:
        response.status_code = 202
    return finish_sync(db, store, claims.tenant_id, result)


@router.put("/documents/{document_id}/grants/{kind}/{recipient_id}")
def grant(
    document_id: str,
    kind: RecipientKind,
    recipient_id: str,
    data: AccessChange,
    claims: Claims,
    db: DB,
    store: Store,
    response: Response,
    version: Version = None,
) -> ChangeResult:
    return _edit(
        document_id, claims, db, store, response, kind, recipient_id, data, version
    )


@router.delete("/documents/{document_id}/grants/{kind}/{recipient_id}")
def revoke(
    document_id: str,
    kind: RecipientKind,
    recipient_id: str,
    claims: Claims,
    db: DB,
    store: Store,
    response: Response,
    version: Version = None,
) -> ChangeResult:
    return _edit(
        document_id,
        claims,
        db,
        store,
        response,
        kind,
        recipient_id,
        AccessChange(),
        version,
        revoke=True,
    )


@router.patch("/documents/{document_id}/classification")
def classify(
    document_id: str,
    data: ClassificationChange,
    claims: Claims,
    db: DB,
    store: Store,
    response: Response,
    version: Version = None,
) -> ChangeResult:
    return _edit(
        document_id,
        claims,
        db,
        store,
        response,
        "classification",
        data.classification,
        data,
        version,
    )


@router.post("/admin/documents/{document_id}/approvals/{approval_id}/approve")
def approve(
    document_id: str,
    approval_id: str,
    data: Confirmation,
    claims: Claims,
    db: DB,
    store: Store,
    version: Version = None,
) -> ChangeResult:
    with manage_document(db, claims, document_id) as manager:
        check_preview(manager, version, kind="approval", value=approval_id)
        manager.approve(approval_id, data.confirm)
        result = ChangeResult(
            document_id=manager.doc.id, sync_pending=manager.doc.acl_sync_pending
        )
    return finish_sync(db, store, claims.tenant_id, result)
