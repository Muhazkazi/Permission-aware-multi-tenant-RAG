"""Shared SQL locking, ACL edits and post-commit vector synchronization."""

import getpass
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import delete, select, update
from sqlalchemy.exc import NoResultFound
from sqlalchemy.orm import Session

from app.core.classification import Classification
from app.db.models import (
    AdminAuditLog,
    Document,
    DocumentApproval,
    DocumentPermission,
    DocumentUserPermission,
    Role,
    Tenant,
    User,
)
from app.db.models.document import DocumentStatus
from app.services.vector_store import VectorStore


class AclSyncPending(RuntimeError):
    """SQL is committed; repeat the same operation to retry the payload sync."""


def locked_document(session: Session, tenant_id: str, document_id: str) -> Document:
    if session.get_bind().dialect.name == "sqlite":
        # SQLite ignores FOR UPDATE. Serialize the sync with other writers too.
        session.execute(
            update(Document)
            .where(Document.tenant_id == tenant_id, Document.id == document_id)
            .values(updated_at=Document.updated_at)
        )
    return session.scalars(
        select(Document)
        .where(Document.tenant_id == tenant_id, Document.id == document_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


def mark_acl_changed(session: Session, doc: Document) -> None:
    doc.acl_sync_pending = True
    # Never apply a previously requested change to a different ACL.
    session.execute(
        delete(DocumentApproval).where(
            DocumentApproval.tenant_id == doc.tenant_id,
            DocumentApproval.document_id == doc.id,
        )
    )


def sync_committed_acl(
    session: Session, store: VectorStore, tenant_id: str, document_id: str
) -> None:
    # Read the latest committed state under the same lock used by all ACL edits.
    try:
        with session.begin():
            doc = locked_document(session, tenant_id, document_id)
            if doc.status == DocumentStatus.DELETED:
                return
            session.expire(doc, ["permissions", "user_permissions"])
            store.active(session, writing=True).sync_document_acl(doc)
            doc.acl_sync_pending = False
    except Exception:
        raise AclSyncPending("ACL committed; vector sync needs retry.") from None


@contextmanager
def _edit_document_acl(
    session: Session,
    store: VectorStore,
    tenant_id: str,
    document_id: str,
) -> Iterator[Document]:
    with session.begin():
        session.scalars(
            select(Tenant.id).where(Tenant.id == tenant_id).with_for_update()
        ).one()
        doc = locked_document(session, tenant_id, document_id)
        if doc.status == DocumentStatus.DELETED:
            raise NoResultFound("Document not found.")
        yield doc
        mark_acl_changed(session, doc)
    sync_committed_acl(session, store, tenant_id, document_id)


def set_read_grant(
    session: Session, doc: Document, recipient: Role | User, grant: bool
) -> bool:
    """Stage an idempotent read grant under the document lock."""
    if recipient.tenant_id != doc.tenant_id:
        raise ValueError("Invalid grant scope.")
    if isinstance(recipient, Role):
        model, key = DocumentPermission, "role_id"
    else:
        model, key = DocumentUserPermission, "user_id"
    scope = {
        "tenant_id": doc.tenant_id,
        "document_id": doc.id,
        "permission": "read",
        key: recipient.id,
    }
    permission = session.scalar(select(model).filter_by(**scope))
    if grant and permission is None:
        session.add(model(**scope))
    elif not grant and permission is not None:
        session.delete(permission)
    else:
        return False
    return True


def change_classification(
    session: Session,
    store: VectorStore,
    *,
    tenant_id: str,
    document_id: str,
    classification: Classification,
) -> None:
    level = Classification(classification)
    with _edit_document_acl(session, store, tenant_id, document_id) as doc:
        doc.classification = level
        session.add(
            AdminAuditLog(
                tenant_id=tenant_id,
                actor="operator:" + getpass.getuser(),
                action="document.classify",
                target=f"{document_id}/{level.value}",
            )
        )


def change_read_grant(
    session: Session,
    store: VectorStore,
    *,
    tenant_id: str,
    document_id: str,
    role_id: str | None = None,
    user_id: str | None = None,
    grant: bool,
) -> None:
    if (role_id is None) == (user_id is None):
        raise ValueError("Specify exactly one of role_id or user_id.")
    model, rid = (Role, role_id) if role_id is not None else (User, user_id)
    with _edit_document_acl(session, store, tenant_id, document_id) as doc:
        recipient = session.scalars(
            select(model).where(model.id == rid, model.tenant_id == doc.tenant_id)
        ).one()
        set_read_grant(session, doc, recipient, grant)
        session.add(
            AdminAuditLog(
                tenant_id=doc.tenant_id,
                actor="operator:" + getpass.getuser(),
                action="document.grant" if grant else "document.revoke",
                target=f"{doc.id}/{recipient.id}",
            )
        )
