"""Tenant reports and company security policies."""

from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import and_, case, func, literal, select, union_all

from app.api.routes.management import DB, Admin, Limit, Offset
from app.core.config import get_settings
from app.db.models import (
    AdminAuditLog as Log,
)
from app.db.models import (
    AIUsage,
    Document,
    DocumentPermission,
    RetrievalAuditLog,
    SecurityAlert,
    User,
    UserRole,
)
from app.db.models.document import DocumentStatus
from app.schemas.management import AIPolicy, MfaPolicy
from app.services.management import admin_transaction, set_admin_mfa
from app.services.quota import counters

router = APIRouter(prefix="/admin", tags=["tenant administration"])


class QuotaReport(BaseModel):
    used_bytes: int
    reserved_bytes: int
    storage_limit: int
    documents: int
    document_limit: int
    active_uploads: int
    upload_slots: int
    uploads_today: int
    upload_limit: int
    queries_today: int
    query_limit: int


@router.get("/usage")
def company_usage(admin: Admin, db: DB) -> QuotaReport:
    with admin_transaction(db, admin) as scope:
        settings = get_settings().company_limits(scope.tenant.id)
        _, usage = counters(db, scope.tenant.id, settings)
        scope.record("quota.view", scope.tenant.id)
        return QuotaReport(
            used_bytes=usage.used_bytes,
            reserved_bytes=usage.reserved_bytes,
            storage_limit=settings.tenant_storage_bytes,
            documents=usage.documents,
            document_limit=settings.tenant_document_limit,
            active_uploads=usage.slots,
            upload_slots=settings.tenant_upload_slots,
            uploads_today=usage.uploads,
            upload_limit=settings.tenant_daily_uploads,
            queries_today=usage.queries,
            query_limit=settings.tenant_daily_queries,
        )


class AIReport(AIPolicy):
    requests: int
    external_attempts: int
    prompt_tokens: int
    completion_tokens: int
    estimated_requests: int
    errors: int
    refusals: int


@router.get("/ai")
def ai_report(admin: Admin, db: DB) -> AIReport:
    with admin_transaction(db, admin) as scope:
        tid = scope.tenant.id
        totals = db.execute(
            select(
                func.count(AIUsage.id),
                func.sum(case((AIUsage.external, AIUsage.attempts), else_=0)),
                func.sum(AIUsage.prompt_tokens),
                func.sum(AIUsage.completion_tokens),
                func.count(case((AIUsage.estimated, 1))),
                func.count(case((AIUsage.outcome == "error", 1))),
                func.count(case((AIUsage.outcome == "refused", 1))),
            ).where(AIUsage.tenant_id == tid)
        ).one()
        scope.record("ai.usage.view", tid)
        return AIReport(
            allow_external_ai=scope.tenant.allow_external_ai,
            requests=totals[0],
            external_attempts=totals[1] or 0,
            prompt_tokens=totals[2] or 0,
            completion_tokens=totals[3] or 0,
            estimated_requests=totals[4],
            errors=totals[5],
            refusals=totals[6],
        )


@router.put("/ai", status_code=204)
def change_ai_policy(data: AIPolicy, admin: Admin, db: DB) -> None:
    with admin_transaction(db, admin) as scope:
        scope.tenant.allow_external_ai = data.allow_external_ai
        scope.record(
            "ai.external.allow" if data.allow_external_ai else "ai.external.block",
            scope.tenant.id,
        )


class Grant(BaseModel):
    document_id: str
    name: str


class RoleDetails(BaseModel):
    members: list[str]
    grants: list[Grant]


@router.get("/roles/{rid}")
def role_details(rid: str, admin: Admin, db: DB) -> RoleDetails:
    with admin_transaction(db, admin) as scope:
        tid = scope.tenant.id
        role = scope.role(rid)
        members = db.scalars(
            select(User.email)
            .join(User.user_roles)
            .where(
                User.tenant_id == tid,
                UserRole.tenant_id == tid,
                UserRole.role_id == role.id,
            )
            .order_by(User.email)
        ).all()
        grants = db.execute(
            select(Document.id, Document.name)
            .join(Document.permissions)
            .where(
                Document.tenant_id == tid,
                DocumentPermission.tenant_id == tid,
                DocumentPermission.role_id == role.id,
            )
            .order_by(Document.name, Document.id)
        )
        scope.record("role.view", role.id)
        return RoleDetails(
            members=list(members),
            grants=[Grant(document_id=doc, name=name) for doc, name in grants],
        )


class Overview(BaseModel):
    users: int
    documents: int
    queries: int
    alerts: int


def security_events(tid, since):
    failures = select(
        Log.id,
        Log.created_at,
        Log.actor.label("actor"),
        Log.action.label("reason"),
        literal(None).label("request_id"),
    ).where(
        Log.tenant_id == tid,
        Log.created_at >= since,
        Log.action.in_(("login.denied", "login.factor_denied")),
    )
    drops = select(
        SecurityAlert.id,
        SecurityAlert.created_at,
        SecurityAlert.user_id,
        SecurityAlert.reason,
        SecurityAlert.request_id,
    ).where(SecurityAlert.tenant_id == tid, SecurityAlert.created_at >= since)
    return union_all(failures, drops).subquery()


@router.get("/overview")
def overview(admin: Admin, db: DB) -> Overview:
    tid = admin.tenant_id
    now = db.scalar(select(func.current_timestamp()))
    monday = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=now.weekday()
    )
    events = security_events(tid, now - timedelta(days=30))

    def count(model, *filters):
        return db.scalar(
            select(func.count())
            .select_from(model)
            .where(model.tenant_id == tid, *filters)
        )

    return Overview(
        users=count(User, User.is_active.is_(True)),
        documents=count(Document, Document.status != DocumentStatus.DELETED),
        queries=count(
            RetrievalAuditLog, RetrievalAuditLog.created_at.between(monday, now)
        ),
        alerts=db.scalar(select(func.count()).select_from(events)),
    )


class ManagementEvent(BaseModel):
    id: str
    created_at: datetime
    actor: str
    action: str
    target: str
    self_grant_reason: str | None


class ActivityPage(BaseModel):
    actions: list[str]
    items: list[ManagementEvent]
    total: int


@router.get("/activity")
def activity(
    admin: Admin,
    db: DB,
    action: Annotated[str | None, Query(max_length=64)] = None,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    limit: Limit = 50,
    offset: Offset = 0,
) -> ActivityPage:
    tid = admin.tenant_id
    since = db.scalar(select(func.current_timestamp())) - timedelta(days=days)
    actions = db.scalars(
        select(Log.action).where(Log.tenant_id == tid).distinct().order_by(Log.action)
    )
    filters = [Log.tenant_id == tid, Log.created_at >= since]
    if action:
        filters.append(Log.action == action)
    rows = db.execute(
        select(Log, User.email)
        .outerjoin(User, and_(User.tenant_id == tid, User.id == Log.actor))
        .where(*filters)
        .order_by(Log.created_at.desc(), Log.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return ActivityPage(
        actions=list(actions),
        total=db.scalar(select(func.count()).select_from(Log).where(*filters)),
        items=[
            ManagementEvent(
                id=row.id,
                created_at=row.created_at,
                actor=email or row.actor,
                action=row.action,
                target=row.target,
                self_grant_reason=row.self_grant_reason,
            )
            for row, email in rows
        ],
    )


class SecurityEvent(BaseModel):
    id: str
    created_at: datetime
    person: str | None
    reason: str
    request_id: str | None


class SecurityPage(BaseModel):
    require_admin_mfa: bool
    items: list[SecurityEvent]
    total: int


@router.get("/security")
def security(
    admin: Admin,
    db: DB,
    kind: Literal["all", "login", "drop"] = "all",
    limit: Limit = 50,
    offset: Offset = 0,
) -> SecurityPage:
    tid = admin.tenant_id
    events = security_events(
        tid, db.scalar(select(func.current_timestamp())) - timedelta(days=30)
    )
    filters = []
    if kind == "login":
        filters.append(events.c.request_id.is_(None))
    if kind == "drop":
        filters.append(events.c.request_id.is_not(None))
    rows = db.execute(
        select(events, User.email)
        .outerjoin(User, and_(User.tenant_id == tid, User.id == events.c.actor))
        .where(*filters)
        .order_by(events.c.created_at.desc(), events.c.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return SecurityPage(
        require_admin_mfa=admin.tenant.require_admin_mfa,
        total=db.scalar(select(func.count()).select_from(events).where(*filters)),
        items=[
            SecurityEvent(
                id=r.id,
                created_at=r.created_at,
                person=r.email,
                reason=r.reason,
                request_id=r.request_id,
            )
            for r in rows
        ],
    )


@router.patch("/security", status_code=204)
def change_policy(data: MfaPolicy, admin: Admin, db: DB) -> None:
    with admin_transaction(db, admin) as scope:
        set_admin_mfa(scope, data.require_admin_mfa)
