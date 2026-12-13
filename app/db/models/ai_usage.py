"""One content-free usage summary for each audited answer attempt."""

from datetime import datetime

from sqlalchemy import (
    DDL,
    Boolean,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    event,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.ai_usage_ddl_v1 import usage_triggers
from app.db.base import Base


class AIUsage(Base):
    __tablename__ = "ai_usage_logs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "user_id", "id"],
            [
                "retrieval_audit_logs.tenant_id",
                "retrieval_audit_logs.user_id",
                "retrieval_audit_logs.id",
            ],
            name="fk_ai_usage_request_owner",
            ondelete="RESTRICT",
        ),
        Index("ix_ai_usage_tenant_time", "tenant_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(String(36))
    model: Mapped[str] = mapped_column(String(128))
    external: Mapped[bool] = mapped_column(Boolean)
    outcome: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int] = mapped_column(Integer)
    prompt_tokens: Mapped[int] = mapped_column(Integer)
    completion_tokens: Mapped[int] = mapped_column(Integer)
    estimated: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now())


for dialect in ("sqlite", "mysql"):
    for statement in usage_triggers(dialect).values():
        event.listen(
            AIUsage.__table__,
            "after_create",
            DDL(statement).execute_if(dialect=dialect),
        )
