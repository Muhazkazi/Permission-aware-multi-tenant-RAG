"""Collect explicit feedback and expose a minimal tenant-only review queue."""

from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.deps import get_current_tenant_principal
from app.api.routes.management import DB, Admin, Limit, Offset
from app.core.config import get_settings
from app.core.principal import AuthenticatedPrincipal
from app.db.models import Feedback, RetrievalAuditLog
from app.services.auth_sessions import now
from app.services.management import admin_transaction

router = APIRouter(tags=["feedback"])
Kind = Literal["product", "bug", "answer"]
Vote = Literal["up", "down"]
Reason = Literal["wrong", "incomplete", "bad_source", "too_slow", "other"]
Status = Literal["new", "reviewed", "resolved"]
Comment = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


class Rating(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["answer"]
    request_id: UUID
    vote: Vote
    reason: Reason | None = None
    comment: Comment | None = Field(default=None, repr=False)


class ProductFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["product", "bug"]
    comment: Comment = Field(repr=False)


class FeedbackItem(BaseModel):
    id: str
    kind: Kind
    status: Status
    vote: Vote | None
    reason: Reason | None
    comment: str | None = Field(repr=False)
    created_at: datetime


class FeedbackPage(BaseModel):
    items: list[FeedbackItem]
    total: int


class FeedbackStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Status


@router.post("/feedback", status_code=204)
def submit_feedback(
    data: Rating | ProductFeedback,
    principal: Annotated[AuthenticatedPrincipal, Depends(get_current_tenant_principal)],
    db: DB,
) -> None:
    tid, uid = principal.tenant_id, principal.user.id
    row = Feedback(tenant_id=tid, user_id=uid, kind=data.kind, comment=data.comment)
    try:
        if isinstance(data, Rating):
            # Never load the query, retrieved chunks or document text.
            request_id = db.scalar(
                select(RetrievalAuditLog.id).where(
                    RetrievalAuditLog.tenant_id == tid,
                    RetrievalAuditLog.user_id == uid,
                    RetrievalAuditLog.id == str(data.request_id),
                    RetrievalAuditLog.details_json["action"].as_string() == "rag.query",
                    RetrievalAuditLog.outcome.in_(("success", "no_results")),
                )
            )
            if request_id is None:
                raise HTTPException(404, "Answer not found.")
            row.request_id, row.vote, row.reason = request_id, data.vote, data.reason
        db.add(row)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, "Feedback conflicts with an existing record."
        ) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Feedback is unavailable.") from None


@router.get("/admin/feedback")
def list_feedback(
    admin: Admin,
    db: DB,
    kind: Kind | None = None,
    status: Status | None = None,
    vote: Vote | None = None,
    reason: Reason | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> FeedbackPage:
    with admin_transaction(db, admin) as scope:
        filters = [
            Feedback.tenant_id == scope.tenant.id,
            Feedback.created_at
            >= now() - timedelta(days=get_settings().feedback_retention_days),
        ]
        for column, value in (
            (Feedback.kind, kind),
            (Feedback.status, status),
            (Feedback.vote, vote),
            (Feedback.reason, reason),
        ):
            if value is not None:
                filters.append(column == value)
        total = db.scalar(select(func.count()).select_from(Feedback).where(*filters))
        rows = db.execute(
            select(
                Feedback.id,
                Feedback.kind,
                Feedback.status,
                Feedback.vote,
                Feedback.reason,
                Feedback.comment,
                Feedback.created_at,
            )
            .where(*filters)
            .order_by(Feedback.created_at.desc(), Feedback.id.desc())
            .limit(limit)
            .offset(offset)
        )
        result = FeedbackPage(
            items=[FeedbackItem(**r) for r in rows.mappings()], total=total
        )
        scope.record("feedback.list", scope.tenant.id)
        return result


@router.patch("/admin/feedback/{feedback_id}", status_code=204)
def review_feedback(
    feedback_id: str, data: FeedbackStatus, admin: Admin, db: DB
) -> None:
    with admin_transaction(db, admin) as scope:
        row = db.scalar(
            select(Feedback)
            .where(
                Feedback.tenant_id == scope.tenant.id,
                Feedback.id == feedback_id,
                Feedback.created_at
                >= now() - timedelta(days=get_settings().feedback_retention_days),
            )
            .with_for_update()
        )
        if row is None:
            raise HTTPException(404, "Feedback not found.")
        row.status = data.status
        scope.record("feedback." + data.status, row.id)
