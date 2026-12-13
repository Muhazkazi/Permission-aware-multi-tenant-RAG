"""Tenant-owned feedback. Answers, questions and citations stay out of this table."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name="fk_feedback_author",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "user_id", "request_id"],
            [
                "retrieval_audit_logs.tenant_id",
                "retrieval_audit_logs.user_id",
                "retrieval_audit_logs.id",
            ],
            name="fk_feedback_request_owner",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "request_id", name="uq_feedback_rating"),
        CheckConstraint(
            "status IN ('new','reviewed','resolved')", name="ck_feedback_status"
        ),
        CheckConstraint(
            "(kind = 'answer' AND request_id IS NOT NULL AND vote IS NOT NULL "
            "AND vote IN ('up','down')) OR (kind IN ('product','bug') AND "
            "request_id IS NULL AND vote IS NULL AND reason IS NULL "
            "AND comment IS NOT NULL)",
            name="ck_feedback_kind",
        ),
        CheckConstraint(
            "reason IN ('wrong','incomplete','bad_source','too_slow','other')",
            name="ck_feedback_reason",
        ),
        Index("ix_feedback_tenant_time", "tenant_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(String(36))
    request_id: Mapped[str | None] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(16))
    vote: Mapped[str | None] = mapped_column(String(4))
    reason: Mapped[str | None] = mapped_column(String(20))
    comment: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), server_default="new")
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now())
