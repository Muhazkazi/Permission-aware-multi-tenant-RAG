"""Durable accounting across replicas. A document ID is its operation ID."""

from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Counter(Base):
    __tablename__ = "quota_counters"
    __table_args__ = (
        CheckConstraint(
            "slots >= 0 AND documents >= 0 AND used_bytes >= 0 AND reserved_bytes >= 0",
            name="ck_quota_nonnegative",
        ),
    )

    scope: Mapped[str] = mapped_column(String(40), primary_key=True)
    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"), unique=True)
    day: Mapped[date]
    initialized: Mapped[bool] = mapped_column(default=False)
    slots: Mapped[int] = mapped_column(default=0)
    documents: Mapped[int] = mapped_column(default=0)
    used_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    reserved_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    uploads: Mapped[int] = mapped_column(default=0)
    queries: Mapped[int] = mapped_column(default=0)


class Reservation(Base):
    __tablename__ = "upload_reservations"
    __table_args__ = (
        Index("ix_reservation_expiry", "state", "expires"),
        CheckConstraint(
            "state IN ('receiving','queued','processing','stored','released')",
            name="ck_reservation_state",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"))
    storage_key: Mapped[str] = mapped_column(String(512))
    state: Mapped[str] = mapped_column(String(16))
    generation: Mapped[int] = mapped_column(default=1)
    expires: Mapped[datetime | None]
    created: Mapped[datetime]
    charge: Mapped[int] = mapped_column(BigInteger)
