"""Company management transactions lock the tenant before changing privileges."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.passwords import hash_password
from app.core.principal import AuthenticatedPrincipal
from app.db.models import (
    AdminAuditLog,
    Document,
    DocumentPermission,
    Invitation,
    LoginSession,
    Role,
    SSOPolicy,
    Tenant,
    User,
    UserRole,
)
from app.integrations.mail import InvitationMailer
from app.schemas.management import CompanyInput
from app.services.auth_limits import account_limit
from app.services.auth_sessions import now, revoke_sessions
from app.services.vector_store import VectorStore


class ManagementError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status


@contextmanager
def transaction(session: Session):
    try:
        with session.begin():
            yield
    except IntegrityError:
        raise ManagementError(409, "Conflict with existing records.") from None
    except SQLAlchemyError:
        raise ManagementError(503, "Management service unavailable.") from None


@dataclass
class Management:
    db: Session
    tenant: Tenant
    actor: str

    def record(
        self, action: str, target: str, *, self_grant_reason: str | None = None
    ) -> None:
        self.db.add(
            AdminAuditLog(
                tenant_id=self.tenant.id,
                actor=self.actor,
                action=action,
                target=target,
                self_grant_reason=self_grant_reason,
            )
        )

    def user(self, uid: str) -> User:
        user = self.db.scalar(
            select(User).where(User.tenant_id == self.tenant.id, User.id == uid)
        )
        if user is None:
            raise ManagementError(404, "User not found.")
        return user

    def role(self, rid: str) -> Role:
        role = self.db.scalar(
            select(Role)
            .where(Role.tenant_id == self.tenant.id, Role.id == rid)
            .with_for_update()
        )
        if role is None:
            raise ManagementError(404, "Role not found.")
        return role

    def admins(self):
        return (
            select(User.id)
            .select_from(UserRole)
            .join(UserRole.user)
            .join(UserRole.role)
            .where(
                UserRole.tenant_id == self.tenant.id,
                Role.name == "admin",
                User.is_active.is_(True),
            )
        )

    def protect_last_admin(self, uid: str):
        policy = self.db.get(SSOPolicy, self.tenant.id)
        if policy and policy.break_glass_id == uid:
            raise ManagementError(409, "Replace the emergency admin first.")
        ids = self.db.scalars(self.admins()).all()
        if ids == [uid]:
            raise ManagementError(409, "The company must retain an active admin.")


@contextmanager
def company_transaction(
    session: Session, tid: str, actor: str, *, closure=False
) -> Iterator[Management]:
    # Auth/token lookup may have established an older REPEATABLE READ snapshot.
    # Only scalar IDs cross this boundary. The first statement in the fresh
    # transaction serializes all management writes, including bootstrap/accept.
    session.rollback()
    with transaction(session):
        if session.get_bind().dialect.name == "sqlite":
            # SQLite ignores FOR UPDATE. Acquire the writer lock before any read.
            session.execute(
                update(Tenant)
                .where(Tenant.id == tid)
                .values(updated_at=Tenant.updated_at)
            )
        tenant = session.scalar(
            select(Tenant).where(Tenant.id == tid).with_for_update()
        )
        if tenant is None or (tenant.closure_state and not closure):
            raise ManagementError(404, "Company not found.")
        yield Management(session, tenant, actor)


@contextmanager
def admin_transaction(session: Session, principal: AuthenticatedPrincipal):
    uid = principal.user.id
    signed_admin = [role.id for role in principal.roles if role.name == "admin"]
    with company_transaction(session, principal.tenant_id, uid) as scope:
        # A logout or policy change can commit while waiting for the tenant lock.
        family = (
            session.get(LoginSession, principal.session_id)
            if principal.session_id
            else None
        )
        if (
            not family
            or family.revoked
            or family.expires_at <= now()
            or family.tenant_id != scope.tenant.id
            or family.user_id != uid
            or (scope.tenant.require_admin_mfa and not family.mfa_verified)
            or not scope.tenant.is_active
            or session.scalar(
                scope.admins().where(User.id == uid, Role.id.in_(signed_admin))
            )
            is None
        ):
            raise ManagementError(403, "Insufficient access.")
        yield scope


def create_company(session: Session, data: CompanyInput, actor: str) -> str:
    with transaction(session):
        tenant = Tenant(name=data.name, slug=data.slug)
        session.add(tenant)
        session.flush()
        session.add(Role(tenant_id=tenant.id, name="admin"))
        scope = Management(session, tenant, actor)
        scope.record("company.create", tenant.id)
        return tenant.id


def issue_invite(scope: Management, email: str, *, first_admin: bool = False) -> str:
    if not scope.tenant.is_active:
        raise ManagementError(409, "Company suspended.")
    tid = scope.tenant.id
    if scope.db.scalar(
        select(User.id).where(User.email == email, User.tenant_id == tid)
    ):
        raise ManagementError(409, "Account already exists.")
    if first_admin:
        if scope.db.scalar(scope.admins().limit(1)):
            raise ManagementError(409, "Company already has an active admin.")
        # Only one pending bootstrap invitation can confer this privilege.
        scope.db.execute(
            delete(Invitation).where(
                Invitation.tenant_id == tid, Invitation.first_admin.is_(True)
            )
        )
    scope.db.execute(
        delete(Invitation).where(Invitation.tenant_id == tid, Invitation.email == email)
    )
    token = token_urlsafe(32)
    invite = Invitation(
        tenant_id=tid,
        email=email,
        first_admin=first_admin,
        token_hash=sha256(token.encode()).hexdigest(),
        expires_at=datetime.now(timezone.utc).replace(tzinfo=None)
        + timedelta(hours=24),
    )
    scope.db.add(invite)
    scope.db.flush()
    scope.record(
        "invitation.first_admin" if first_admin else "invitation.issue", invite.id
    )
    return token


def deliver(mail: InvitationMailer, email: str, slug: str, token: str):
    try:
        mail.send(email, slug, token)
    except Exception:
        raise ManagementError(
            503, "Invitation delivery unconfirmed. Reissue the invitation."
        ) from None


def accept_invite(session: Session, token: str, password: str) -> str:
    digest = sha256(token.encode()).hexdigest()
    invalid = "Invalid or expired invitation."
    with transaction(session):
        tid = session.scalar(
            select(Invitation.tenant_id).where(Invitation.token_hash == digest)
        )
    if tid is None:
        raise ManagementError(400, invalid)
    with company_transaction(session, tid, "invitee") as scope:
        invite = session.scalar(
            select(Invitation).where(
                Invitation.tenant_id == tid, Invitation.token_hash == digest
            )
        )
        if (
            invite is None
            or invite.expires_at <= datetime.now(timezone.utc).replace(tzinfo=None)
            or not scope.tenant.is_active
        ):
            raise ManagementError(400, invalid)
        account_limit("invite", scope.tenant.slug, invite.email)
        if invite.first_admin and session.scalar(scope.admins().limit(1)):
            raise ManagementError(400, invalid)
        user = User(
            tenant_id=tid, email=invite.email, password_hash=hash_password(password)
        )
        session.add(user)
        session.flush()
        scope.actor = user.id
        if invite.first_admin:
            role = session.scalar(
                select(Role).where(Role.tenant_id == tid, Role.name == "admin")
            )
            if role is None:  # migrated company without a previous admin role
                role = Role(tenant_id=tid, name="admin")
                session.add(role)
                session.flush()
            session.add(UserRole(tenant_id=tid, user_id=user.id, role_id=role.id))
            scope.record("membership.assign", f"{user.id}/{role.id}")
        scope.record("invitation.accept", invite.id)
        session.delete(invite)
        return tid


def set_admin_mfa(scope: Management, required: bool):
    scope.tenant.require_admin_mfa = required
    if required:
        scope.db.execute(
            update(LoginSession)
            .where(
                LoginSession.tenant_id == scope.tenant.id,
                LoginSession.user_id.in_(scope.admins()),
                LoginSession.mfa_verified.is_(False),
            )
            .values(revoked=True)
        )
    policy = "required" if required else "optional"
    scope.record("company.admin_mfa." + policy, scope.tenant.id)


def set_active(scope: Management, uid: str, active: bool):
    user = scope.user(uid)
    if not active:
        scope.protect_last_admin(user.id)
        revoke_sessions(scope.db, scope.tenant.id, user.id)
    user.is_active = active
    scope.record("user.reactivate" if active else "user.deactivate", user.id)


def set_membership(scope: Management, uid: str, rid: str, assign: bool):
    user = scope.user(uid)
    role = scope.role(rid)
    # MySQL collation can match several spellings of one primary key.
    uid, rid = user.id, role.id
    key = (scope.tenant.id, uid, rid)
    membership = scope.db.get(UserRole, key)
    if assign and membership is None:
        if uid == scope.actor:
            raise ManagementError(403, "Another admin must assign your roles.")
        if role.name == "admin" and scope.tenant.require_admin_mfa:
            revoke_sessions(scope.db, scope.tenant.id, uid)
        scope.db.add(UserRole(tenant_id=scope.tenant.id, user_id=uid, role_id=rid))
    if not assign and membership is not None:
        if role.name == "admin":
            scope.protect_last_admin(uid)
        scope.db.delete(membership)
    scope.record("membership.assign" if assign else "membership.remove", f"{uid}/{rid}")


def reserve_admin(name: str):
    if name.strip().casefold() == "admin":
        raise ManagementError(409, "The admin role is reserved.")


def save_role(scope: Management, name: str, rid: str | None = None) -> Role:
    role = scope.role(rid) if rid else Role(tenant_id=scope.tenant.id)
    if rid:
        reserve_admin(role.name)
    reserve_admin(name)
    role.name = name
    scope.db.add(role)
    scope.db.flush()
    scope.record("role.rename" if rid else "role.create", role.id)
    return role


def delete_role(scope: Management, rid: str, store: VectorStore):
    role = scope.role(rid)
    reserve_admin(role.name)
    rid = role.id
    tid = scope.tenant.id
    for model in (UserRole, DocumentPermission):
        if scope.db.scalar(
            select(func.count())
            .select_from(model)
            .where(model.tenant_id == tid, model.role_id == rid)
        ):
            raise ManagementError(409, "Remove assignments and document grants first.")
    # A previously revoked grant may have committed in SQL but failed vector
    # sync. Repair those documents under the same lock used by grant writers.
    try:
        store = store.active(scope.db, writing=True)
        for doc_id in store.documents_with_role(tid, rid):
            doc = scope.db.scalars(
                select(Document)
                .where(Document.tenant_id == tid, Document.id == doc_id)
                .with_for_update()
            ).one()
            store.sync_document_acl(doc)
    except Exception:
        raise ManagementError(
            503, "Vector synchronization incomplete. Retry deletion."
        ) from None
    scope.db.execute(delete(Role).where(Role.tenant_id == tid, Role.id == rid))
    scope.record("role.delete", rid)
