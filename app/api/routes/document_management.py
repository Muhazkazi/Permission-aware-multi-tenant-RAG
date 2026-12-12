"""Tenant-scoped metadata and read-grant administration."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_verified_claims
from app.core.tokens import AccessTokenClaims
from app.db.models import Document
from app.db.models.document import DocumentStatus
from app.db.session import get_db_session
from app.schemas.document_management import (
    AccessChange,
    AdminDocument,
    ChangeResult,
    ClassificationChange,
    Confirmation,
    GrantView,
    LifecycleView,
    RecipientKind,
    RenameDocument,
)
from app.schemas.documents import DocumentResponse
from app.services.document_management import (
    finish_sync,
    manage_document,
    management_scope,
    status_document,
)
from app.services.document_service import list_document_metadata
from app.services.management import ManagementError
from app.services.vector_store import VectorStore, get_vector_store

router = APIRouter(tags=["document management"])
Claims = Annotated[AccessTokenClaims, Depends(get_verified_claims)]
DB = Annotated[Session, Depends(get_db_session)]
Store = Annotated[VectorStore, Depends(get_vector_store)]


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
def delete_document(document_id: str, claims: Claims, db: DB) -> LifecycleView:
    """Commit the tombstone and durable cleanup request before returning."""
    with manage_document(db, claims, document_id, include_deleted=True) as manager:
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
def grants(document_id: str, claims: Claims, db: DB, store: Store) -> GrantView:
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
    *,
    revoke: bool = False,
) -> ChangeResult:
    with manage_document(db, claims, document_id) as manager:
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
) -> ChangeResult:
    return _edit(document_id, claims, db, store, response, kind, recipient_id, data)


@router.delete("/documents/{document_id}/grants/{kind}/{recipient_id}")
def revoke(
    document_id: str,
    kind: RecipientKind,
    recipient_id: str,
    claims: Claims,
    db: DB,
    store: Store,
    response: Response,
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
    )


@router.post("/admin/documents/{document_id}/approvals/{approval_id}/approve")
def approve(
    document_id: str,
    approval_id: str,
    data: Confirmation,
    claims: Claims,
    db: DB,
    store: Store,
) -> ChangeResult:
    with manage_document(db, claims, document_id) as manager:
        manager.approve(approval_id, data.confirm)
        result = ChangeResult(
            document_id=manager.doc.id, sync_pending=manager.doc.acl_sync_pending
        )
    return finish_sync(db, store, claims.tenant_id, result)
