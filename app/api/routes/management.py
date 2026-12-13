"""Tenant management endpoints. Invitation acceptance uses a one-time capability."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import require_role
from app.core.principal import AuthenticatedPrincipal
from app.db.models import DocumentPermission, Role, User, UserRole
from app.db.session import get_db_session
from app.integrations.mail import InvitationMailer, get_mailer
from app.schemas.management import (
    AcceptInput,
    InviteInput,
    RoleInput,
    RoleSummary,
    RoleView,
    StatusInput,
    UserView,
)
from app.services import management as mgmt
from app.services.auth_limits import account_limit
from app.services.vector_store import VectorStore, get_vector_store

router = APIRouter(prefix="/admin", tags=["tenant administration"])
invites = APIRouter(prefix="/auth/invitations", tags=["invitations"])
Admin = Annotated[AuthenticatedPrincipal, Depends(require_role("admin"))]
DB = Annotated[Session, Depends(get_db_session)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.get("/users")
def list_users(
    admin: Admin,
    db: DB,
    limit: Limit = 50,
    offset: Offset = 0,
    search: Annotated[str, Query(max_length=320)] = "",
) -> list[UserView]:
    with mgmt.admin_transaction(db, admin) as scope:
        users = db.scalars(
            select(User)
            .where(
                User.tenant_id == scope.tenant.id,
                func.lower(User.email).contains(search.lower(), autoescape=True),
            )
            .options(selectinload(User.user_roles))
            .order_by(User.email, User.id)
            .offset(offset)
            .limit(limit)
        )
        result = [
            UserView(
                id=u.id,
                email=u.email,
                is_active=u.is_active,
                role_ids=sorted(m.role_id for m in u.user_roles),
            )
            for u in users
        ]
        scope.record("user.list", scope.tenant.id)
        return result


@router.post("/invitations", status_code=204)
def invite_user(
    data: InviteInput,
    admin: Admin,
    db: DB,
    mail: Annotated[InvitationMailer, Depends(get_mailer)],
) -> None:
    with mgmt.admin_transaction(db, admin) as scope:
        slug = scope.tenant.slug
        account_limit("invite-issuer", scope.tenant.id, scope.actor)
        account_limit("invite", slug, data.email)
        token = mgmt.issue_invite(scope, data.email)
    mgmt.deliver(mail, data.email, slug, token)


@invites.post("/accept", status_code=201)
def accept_invitation(data: AcceptInput, db: DB) -> dict[str, str]:
    tid = mgmt.accept_invite(
        db, data.token.get_secret_value(), data.password.get_secret_value()
    )
    return {"tenant_id": tid}


@router.patch("/users/{uid}", status_code=204)
def user_status(uid: str, data: StatusInput, admin: Admin, db: DB) -> None:
    with mgmt.admin_transaction(db, admin) as scope:
        mgmt.set_active(scope, uid, data.is_active)


@router.get("/roles")
def list_roles(
    admin: Admin, db: DB, limit: Limit = 50, offset: Offset = 0
) -> list[RoleSummary]:
    with mgmt.admin_transaction(db, admin) as scope:

        def count(model):
            return (
                select(func.count())
                .select_from(model)
                .where(model.tenant_id == scope.tenant.id, model.role_id == Role.id)
                .scalar_subquery()
            )

        roles = db.execute(
            select(Role, count(UserRole), count(DocumentPermission))
            .where(Role.tenant_id == scope.tenant.id)
            .order_by(Role.name, Role.id)
            .offset(offset)
            .limit(limit)
        )
        result = [
            RoleSummary(id=r.id, name=r.name, members=m, grants=g) for r, m, g in roles
        ]
        scope.record("role.list", scope.tenant.id)
        return result


@router.post("/roles", status_code=201)
def create_role(data: RoleInput, admin: Admin, db: DB) -> RoleView:
    with mgmt.admin_transaction(db, admin) as scope:
        role = mgmt.save_role(scope, data.name)
        return RoleView(id=role.id, name=role.name)


@router.patch("/roles/{rid}")
def rename_role(rid: str, data: RoleInput, admin: Admin, db: DB) -> RoleView:
    with mgmt.admin_transaction(db, admin) as scope:
        role = mgmt.save_role(scope, data.name, rid)
        return RoleView(id=role.id, name=role.name)


@router.delete("/roles/{rid}", status_code=204)
def delete_role(
    rid: str,
    admin: Admin,
    db: DB,
    store: Annotated[VectorStore, Depends(get_vector_store)],
) -> None:
    with mgmt.admin_transaction(db, admin) as scope:
        mgmt.delete_role(scope, rid, store)


@router.put("/users/{uid}/roles/{rid}", status_code=204)
def assign_role(uid: str, rid: str, admin: Admin, db: DB) -> None:
    with mgmt.admin_transaction(db, admin) as scope:
        mgmt.set_membership(scope, uid, rid, True)


@router.delete("/users/{uid}/roles/{rid}", status_code=204)
def remove_role(uid: str, rid: str, admin: Admin, db: DB) -> None:
    with mgmt.admin_transaction(db, admin) as scope:
        mgmt.set_membership(scope, uid, rid, False)
