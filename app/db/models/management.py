from datetime import datetime
from uuid import uuid4

from sqlalchemy import (
    DDL,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.admin_audit_ddl_v1 import admin_audit_triggers
from app.db.base import Base


class Invitation(Base):
    __tablename__ = "invitations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "email", name="uq_invitation_recipient"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT")
    )
    email: Mapped[str] = mapped_column(String(320))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    first_admin: Mapped[bool] = mapped_column(Boolean())
    expires_at: Mapped[datetime] = mapped_column(DateTime())


class DocumentApproval(Base):
    """One requested self-grant, invalidated on the next ACL change."""

    __tablename__ = "document_approvals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["documents.tenant_id", "documents.id"],
            name="fk_document_approval_document",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "requester_id"],
            ["users.tenant_id", "users.id"],
            name="fk_document_approval_requester",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "document_id",
            "requester_id",
            "kind",
            "value",
            name="uq_document_approval_change",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(String(36))
    document_id: Mapped[str] = mapped_column(String(36))
    requester_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(16))
    value: Mapped[str] = mapped_column(String(36))
    expires_at: Mapped[datetime] = mapped_column(DateTime())


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"
    __table_args__ = (Index("ix_admin_audit_tenant_time", "tenant_id", "created_at"),)

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT")
    )
    actor: Mapped[str] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(64))
    target: Mapped[str] = mapped_column(String(128))
    self_grant_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now())


for dialect in ("mysql", "sqlite"):
    for statement in admin_audit_triggers(dialect).values():
        event.listen(
            AdminAuditLog.__table__,
            "after_create",
            DDL(statement).execute_if(dialect=dialect),
        )
