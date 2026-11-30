"""An explicit read grant to a single user in the document's tenant."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DocumentUserPermission(Base):
    __tablename__ = "document_user_permissions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["documents.tenant_id", "documents.id"],
            name="fk_document_user_permissions_tenant_document",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name="fk_document_user_permissions_tenant_user",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "document_id",
            "user_id",
            name="uq_document_user_permissions_tenant_document_user",
        ),
        CheckConstraint(
            "permission = 'read'", name="ck_document_user_permissions_read_only"
        ),
        Index("ix_document_user_permissions_tenant_user", "tenant_id", "user_id"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    tenant_id: Mapped[str] = mapped_column(
        ForeignKey("tenants.id", ondelete="RESTRICT")
    )
    document_id: Mapped[str] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(String(36))
    permission: Mapped[str] = mapped_column(String(20), default="read")
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now())
