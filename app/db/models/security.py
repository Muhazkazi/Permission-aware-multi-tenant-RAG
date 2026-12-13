from datetime import datetime
from uuid import uuid4

from sqlalchemy import DDL, DateTime, ForeignKeyConstraint, Index, String, event, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.security_ddl_v1 import security_triggers


class SecurityAlert(Base):
    """A dropped retrieval candidate. Never store the payload or query."""

    __tablename__ = "security_alerts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name="fk_security_alert_user",
            ondelete="RESTRICT",
        ),
        Index("ix_security_alert_tenant_time", "tenant_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(String(36))
    request_id: Mapped[str] = mapped_column(String(36))
    reason: Mapped[str] = mapped_column(String(64))
    point_id: Mapped[str] = mapped_column(String(72))
    chunk_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now())


for dialect in ("mysql", "sqlite"):
    for statement in security_triggers(dialect):
        event.listen(
            SecurityAlert.__table__,
            "after_create",
            DDL(statement).execute_if(dialect=dialect),
        )
