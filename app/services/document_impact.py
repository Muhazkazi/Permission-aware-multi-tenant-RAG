"""Preview effective readership under the same lock as the Phase 3 edit."""

from hashlib import sha256

from sqlalchemy import and_, false, func, or_, select, true

from app.core.classification import Classification
from app.db.models import User, UserRole
from app.db.models.document import DocumentStatus
from app.schemas.document_management import AccessImpact, ProposedChange
from app.services.document_management import DocumentManager
from app.services.management import ManagementError


def preview(manager: DocumentManager, change: ProposedChange) -> AccessImpact:
    doc, scope = manager.doc, manager.scope
    kind, value = change.kind, change.value
    if change.revoke and kind not in ("users", "roles"):
        raise ManagementError(422, "Invalid change.")
    if kind == "approval":
        approval = manager.approval(value)
        kind, value = approval.kind, approval.value

    users = {p.user_id for p in doc.user_permissions if p.permission == "read"}
    roles = {p.role_id for p in doc.permissions if p.permission == "read"}
    level = doc.classification

    def readers():
        if doc.status == DocumentStatus.FAILED or (
            kind == "delete" and doc.status != DocumentStatus.READY
        ):
            return false()
        if level == Classification.PUBLIC:
            return true()
        members = select(UserRole.user_id).where(UserRole.tenant_id == doc.tenant_id)
        if level == Classification.CONFIDENTIAL:
            members = members.where(UserRole.role_id.in_(roles))
        return or_(
            User.id.in_(users),
            User.id.in_(members),
            and_(level == Classification.CONFIDENTIAL, User.id == doc.owner_user_id),
        )

    before = readers()
    if kind == "classification":
        if value not in set(Classification) or value == level:
            raise ManagementError(409, "Choose a different classification.")
        level = value
    elif kind in ("users", "roles"):
        if kind == "users":
            recipient = scope.user(value)
            if not recipient.is_active and not change.revoke:
                raise ManagementError(409, "Inactive user.")
            target = users
        else:
            recipient = scope.role(value)
            target = roles
        value = recipient.id
        if (value in target) != change.revoke:
            raise ManagementError(409, "Access has changed.")
        if change.revoke:
            target.remove(value)
        else:
            target.add(value)
    after = false() if kind == "delete" else readers()

    def count(condition):
        return scope.db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.tenant_id == doc.tenant_id, User.is_active.is_(True), condition)
        )

    gained = count(and_(after, ~before))
    lost = count(and_(before, ~after))
    requirement = "confirm"
    if change.kind not in ("approval", "delete") and not change.revoke:
        requirement = manager.requirement(kind, value)
    state = (
        doc.id,
        doc.name,
        doc.status,
        doc.classification,
        change.model_dump_json(),
        gained,
        lost,
        requirement,
    )
    return AccessImpact(
        gained=gained,
        lost=lost,
        requirement=requirement,
        version=sha256(repr(state).encode()).hexdigest(),
    )


def check_preview(manager: DocumentManager, version: str | None, **change):
    # Existing API clients may omit the preview. The browser always presents it.
    if version and preview(manager, ProposedChange(**change)).version != version:
        raise ManagementError(409, "Access has changed. Review the impact again.")
