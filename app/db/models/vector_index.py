"""One database-wide routing decision for the API and ingestion workers."""

from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class VectorIndex(Base):
    __tablename__ = "vector_index"
    __table_args__ = (CheckConstraint("id = 1", name="ck_vector_index_singleton"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    base: Mapped[str] = mapped_column(String(255))
    revision: Mapped[str] = mapped_column(String(40))
    active: Mapped[str | None] = mapped_column(String(64))
    building: Mapped[str | None] = mapped_column(String(64))
    run_id: Mapped[str | None] = mapped_column(String(36))
