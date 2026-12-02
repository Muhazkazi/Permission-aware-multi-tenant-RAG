"""Trusted operator changes to document access, using a dedicated session."""

import getpass
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.classification import Classification
from app.db.models import (
    AdminAuditLog,
    Document,
    DocumentPermission,
    DocumentUserPermission,
    Role,
    Tenant,
    User,
)
from app.services.vector_store import VectorStore


class AclSyncPending(RuntimeError):
    """SQL is committed; repeat the same operation to retry the payload sync."""


@contextmanager
def _edit_document_acl(
    session: Session,
    store: VectorStore,
    tenant_id: str,
    document_id: str,
) -> Iterator[Document]:
    locked = (
        select(Document)
        .where(Document.tenant_id == tenant_id, Document.id == document_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    with session.begin():
        session.scalars(
            select(Tenant.id).where(Tenant.id == tenant_id).with_for_update()
        ).one()
        yield session.scalars(locked).one()

    # Read the latest committed state under the same lock used by all ACL edits.
    try:
        with session.begin():
            doc = session.scalars(locked).one()
            session.expire(doc, ["permissions", "user_permissions"])
            store.sync_document_acl(doc)
    except Exception:
        raise AclSyncPending("ACL committed; vector sync needs retry.") from None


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
    if role_id is not None:
        recipient, recipient_id = Role, role_id
        permission_model = DocumentPermission
        recipient_key = "role_id"
    else:
        recipient, recipient_id = User, user_id
        permission_model = DocumentUserPermission
        recipient_key = "user_id"
    with _edit_document_acl(session, store, tenant_id, document_id) as doc:
        recipient_id = session.scalars(
            select(recipient.id).where(
                recipient.id == recipient_id, recipient.tenant_id == doc.tenant_id
            )
        ).one()
        scope = {
            "tenant_id": doc.tenant_id,
            "document_id": doc.id,
            "permission": "read",
            recipient_key: recipient_id,
        }
        permission = session.scalar(select(permission_model).filter_by(**scope))
        if grant and permission is None:
            session.add(permission_model(**scope))
        elif not grant and permission is not None:
            session.delete(permission)
        session.add(
            AdminAuditLog(
                tenant_id=doc.tenant_id,
                actor="operator:" + getpass.getuser(),
                action="document.grant" if grant else "document.revoke",
                target=f"{doc.id}/{recipient_id}",
            )
        )
