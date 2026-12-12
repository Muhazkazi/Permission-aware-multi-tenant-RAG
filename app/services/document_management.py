"""Document managers edit metadata and grants independently of read access."""

from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import timedelta

from sqlalchemy import exists, or_, select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.orm import Session

from app.core.classification import Classification
from app.core.tokens import AccessTokenClaims
from app.db.models import Document, DocumentApproval, Role, User, UserRole
from app.db.models.document import DocumentStatus
from app.schemas.document_management import (
    AccessChange,
    ChangeResult,
    GrantView,
    PendingApproval,
    Recipient,
    RecipientSearch,
)
from app.services import document_acl as acl
from app.services.auth_service import (
    PrincipalResolutionError,
    resolve_authenticated_principal,
)
from app.services.auth_sessions import now
from app.services.management import (
    Management,
    ManagementError,
    company_transaction,
    transaction,
)
from app.services.vector_store import VectorStore


def _principal(db: Session, claims: AccessTokenClaims):
    try:
        current = resolve_authenticated_principal(db, claims)
    except PrincipalResolutionError:
        raise ManagementError(401, "Could not validate credentials.") from None
    if current.user.id != claims.subject:
        raise ManagementError(401, "Could not validate credentials.")
    roles = tuple(role for role in current.roles if role.id in claims.role_ids)
    principal = replace(current, roles=roles)
    # Newly promoted owners must not bypass self-grant checks with an old JWT.
    if "admin" in current.role_names and "admin" not in principal.role_names:
        raise ManagementError(403, "Refresh your access token.")
    return principal


def status_document(
    db: Session, claims: AccessTokenClaims, document_id: str
) -> Document:
    """Poll the last committed state without waiting on the worker's write lock."""
    with transaction(db):
        principal = _principal(db, claims)
        doc = db.scalar(
            select(Document).where(
                Document.id == document_id, Document.tenant_id == principal.tenant_id
            )
        )
        if doc is None:
            raise ManagementError(404, "Document not found.")
        if (
            doc.owner_user_id != principal.user.id
            and "admin" not in principal.role_names
        ):
            raise ManagementError(403, "Insufficient access.")
        return doc


@contextmanager
def management_scope(db: Session, claims: AccessTokenClaims):
    # Resolve the session and memberships *after* acquiring the company lock.
    with company_transaction(db, claims.tenant_id, claims.subject) as scope:
        yield scope, _principal(db, claims)


@contextmanager
def manage_document(
    db: Session,
    claims: AccessTokenClaims,
    document_id: str,
    *,
    include_deleted: bool = False,
):
    with management_scope(db, claims) as (scope, principal):
        try:
            doc = acl.locked_document(db, scope.tenant.id, document_id)
        except NoResultFound:
            raise ManagementError(404, "Document not found.") from None
        if doc.status == DocumentStatus.DELETED and not include_deleted:
            raise ManagementError(404, "Document not found.")
        admin = "admin" in principal.role_names
        if not admin and doc.owner_user_id != scope.actor:
            raise ManagementError(403, "Insufficient access.")
        yield DocumentManager(scope, doc, admin)


def _widens(db: Session, doc: Document, level: Classification) -> bool:
    if level == doc.classification or doc.classification == Classification.PUBLIC:
        return False
    if (
        level == Classification.PUBLIC
        or doc.classification == Classification.CONFIDENTIAL
    ):
        return True
    # Internal -> confidential can restore a roleless owner's access.
    owner_has_role = db.scalar(
        select(UserRole.role_id).where(
            UserRole.tenant_id == doc.tenant_id, UserRole.user_id == doc.owner_user_id
        )
    )
    return not owner_has_role and not any(
        p.user_id == doc.owner_user_id for p in doc.user_permissions
    )


def _confirm(confirmed: bool):
    if not confirmed:
        raise ManagementError(409, "This widens access. Set confirm to true.")


@dataclass
class DocumentManager:
    scope: Management
    doc: Document
    admin: bool

    def _requests(self):
        return select(DocumentApproval).where(
            DocumentApproval.tenant_id == self.doc.tenant_id,
            DocumentApproval.document_id == self.doc.id,
        )

    def recipients(self, options: RecipientSearch) -> list[Recipient]:
        """A bounded directory scoped to the manager's locked document."""
        users = options.kind == "users"
        model, label = (User, User.email) if users else (Role, Role.name)
        query = select(model.id, label).where(model.tenant_id == self.doc.tenant_id)
        if users:
            query = query.where(User.is_active.is_(True))
        if options.search.strip():
            query = query.where(
                label.icontains(options.search.strip(), autoescape=True)
            )
        rows = self.scope.db.execute(query.order_by(label, model.id).limit(25))
        return [Recipient(id=key, label=name) for key, name in rows]

    def grants(self) -> GrantView:
        doc = self.doc
        requests = []
        if self.admin:
            requests = self.scope.db.scalars(
                self._requests().where(
                    DocumentApproval.expires_at > now(),
                    DocumentApproval.requester_id.in_(self.scope.admins()),
                    or_(
                        DocumentApproval.kind != "roles",
                        exists().where(
                            UserRole.tenant_id == doc.tenant_id,
                            UserRole.user_id == DocumentApproval.requester_id,
                            UserRole.role_id == DocumentApproval.value,
                        ),
                    ),
                )
            ).all()
        user_ids = sorted(p.user_id for p in doc.user_permissions)
        role_ids = sorted(p.role_id for p in doc.permissions)
        users = dict(
            self.scope.db.execute(
                select(User.id, User.email).where(
                    User.tenant_id == doc.tenant_id,
                    User.id.in_(user_ids + [r.requester_id for r in requests]),
                )
            ).all()
        )
        roles = dict(
            self.scope.db.execute(
                select(Role.id, Role.name).where(
                    Role.tenant_id == doc.tenant_id,
                    Role.id.in_(
                        role_ids + [r.value for r in requests if r.kind == "roles"]
                    ),
                )
            ).all()
        )
        pending = []
        for row in requests:
            label = (
                roles.get(row.value)
                if row.kind == "roles"
                else users.get(row.value)
                if row.kind == "users"
                else row.value
            )
            if label is not None:
                pending.append(
                    PendingApproval(
                        id=row.id,
                        kind=row.kind,
                        value=row.value,
                        requester_id=row.requester_id,
                        requester=users[row.requester_id],
                        can_approve=row.requester_id != self.scope.actor,
                        expires_at=row.expires_at,
                        label=label,
                    )
                )
        self.scope.record("document.grants.list", doc.id)
        return GrantView(
            document_id=doc.id,
            classification=doc.classification,
            user_ids=user_ids,
            role_ids=role_ids,
            users=[Recipient(id=uid, label=users[uid]) for uid in user_ids],
            roles=[Recipient(id=rid, label=roles[rid]) for rid in role_ids],
            pending_approvals=pending,
            sync_pending=doc.acl_sync_pending,
        )

    def rename(self, name: str):
        self.doc.name = name
        self.scope.record("document.rename", self.doc.id)

    def mark_deleted(self):
        if self.doc.status == DocumentStatus.DELETED:
            return
        self.doc.status = DocumentStatus.DELETED
        self.doc.work_at = now()
        self.doc.work_token = None
        self.doc.acl_sync_pending = False
        self.scope.record("document.delete", self.doc.id)

    def _request(self, kind: str, value: str) -> str:
        scope = self.scope
        row = scope.db.scalar(
            self._requests().filter_by(requester_id=scope.actor, kind=kind, value=value)
        )
        if row is not None:
            if row.expires_at > now():
                return row.id
            scope.db.delete(row)
            scope.db.flush()
        row = DocumentApproval(
            tenant_id=self.doc.tenant_id,
            document_id=self.doc.id,
            requester_id=scope.actor,
            kind=kind,
            value=value,
            expires_at=now() + timedelta(hours=24),
        )
        scope.db.add(row)
        scope.db.flush()
        scope.record(
            "document.self_grant.request", f"{self.doc.id}/{row.id}/{kind}/{value}"
        )
        return row.id

    def approval(self, approval_id: str) -> DocumentApproval:
        scope = self.scope
        if not self.admin:
            raise ManagementError(403, "Administrator required.")
        row = scope.db.scalar(
            self._requests().where(
                DocumentApproval.id == approval_id, DocumentApproval.expires_at > now()
            )
        )
        if row is None:
            raise ManagementError(404, "Approval request not found.")
        if row.requester_id == scope.actor:
            raise ManagementError(403, "Another admin must approve.")
        if scope.db.scalar(scope.admins().where(User.id == row.requester_id)) is None:
            raise ManagementError(409, "Requester is no longer an active admin.")
        if (
            row.kind == "roles"
            and scope.db.get(
                UserRole, (self.doc.tenant_id, row.requester_id, row.value)
            )
            is None
        ):
            raise ManagementError(409, "Requester no longer belongs to this role.")
        return row

    def approve(self, approval_id: str, confirm: bool):
        scope = self.scope
        row = self.approval(approval_id)
        _confirm(confirm)
        scope.record(
            "document.self_grant.approve", f"{self.doc.id}/{row.id}/{row.requester_id}"
        )
        self.change(row.kind, row.value, AccessChange(confirm=True), approved=row)

    def requirement(self, kind: str, value: str) -> str:
        scope, doc = self.scope, self.doc
        if not self.admin:
            return "confirm"
        if kind == "classification":
            own = (
                doc.classification == Classification.CONFIDENTIAL
                and doc.owner_user_id != scope.actor
            )
        elif kind == "users":
            own = value == scope.actor
        else:
            own = (
                scope.db.get(UserRole, (doc.tenant_id, scope.actor, value)) is not None
            )
        if not own:
            return "confirm"
        if scope.db.scalar(scope.admins().where(User.id != scope.actor)) is not None:
            return "approval"
        return "reason"

    def change(
        self,
        kind: str,
        value: str,
        options: AccessChange,
        *,
        revoke: bool = False,
        approved: DocumentApproval | None = None,
    ) -> str | None:
        """Apply an edit or return its pending approval ID without editing."""
        doc, scope = self.doc, self.scope
        db = scope.db
        recipient = None
        if kind == "classification":
            level = Classification(value)
            if level == doc.classification:
                return None
            if _widens(db, doc, level):
                _confirm(options.confirm)
            action = "document.classify"
        else:
            if kind == "users":
                recipient = scope.user(value)
                exists = any(p.user_id == recipient.id for p in doc.user_permissions)
            elif kind == "roles":
                recipient = scope.role(value)
                exists = any(p.role_id == recipient.id for p in doc.permissions)
            else:
                raise ManagementError(409, "Invalid change.")
            value = recipient.id
            if (exists and not revoke) or (not exists and revoke):
                return None
            if not revoke:
                _confirm(options.confirm)
            action = "document.revoke" if revoke else "document.grant"

        reason = None
        requirement = self.requirement(kind, value)
        if requirement != "confirm" and not revoke and approved is None:
            if requirement == "approval":
                if not options.request_approval:
                    raise ManagementError(
                        403, "Another admin must approve this self-grant."
                    )
                return self._request(kind, value)
            if options.request_approval:
                raise ManagementError(409, "No second active admin is available.")
            if not options.reason:
                raise ManagementError(
                    403, "A single admin must provide a written reason."
                )
            reason = options.reason
        elif options.request_approval:
            raise ManagementError(409, "This change does not require approval.")

        if recipient is None:
            doc.classification = level
        else:
            acl.set_read_grant(db, doc, recipient, not revoke)
        acl.mark_acl_changed(db, doc)
        scope.record(action, f"{doc.id}/{kind}/{value}", self_grant_reason=reason)
        return None


def finish_sync(
    db: Session, store: VectorStore, tenant_id: str, result: ChangeResult | GrantView
):
    """After SQL commit, retry once now and again on the next grants visit."""
    if result.sync_pending:
        for _ in range(2):
            try:
                acl.sync_committed_acl(db, store, tenant_id, result.document_id)
            except acl.AclSyncPending:
                continue
            result.sync_pending = False
            break
    return result
