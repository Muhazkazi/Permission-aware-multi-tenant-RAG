"""Expiring sensitive content, separate from immutable evidence."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKeyConstraint, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RetainedQuery(Base):
    __tablename__ = "retained_queries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "user_id", "request_id"],
            [
                "retrieval_audit_logs.tenant_id",
                "retrieval_audit_logs.user_id",
                "retrieval_audit_logs.id",
            ],
            name="fk_query_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_query_expiry", "tenant_id", "created_at"),
    )
    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(String(36))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
