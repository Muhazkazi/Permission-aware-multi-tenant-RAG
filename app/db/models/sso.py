"""Company-owned OIDC settings and explicitly authorized local accounts."""

from uuid import uuid4

from sqlalchemy import ForeignKey, ForeignKeyConstraint, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SSOProvider(Base):
    __tablename__ = "sso_providers"

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), primary_key=True)
    provider: Mapped[str] = mapped_column(String(16), primary_key=True)
    domain: Mapped[str] = mapped_column(String(253))
    client_id: Mapped[str] = mapped_column(String(255))
    encrypted_secret: Mapped[str] = mapped_column(Text)
    directory_id: Mapped[str | None] = mapped_column(String(36))
    revision: Mapped[str] = mapped_column(String(36), default=lambda: str(uuid4()))


class SSOIdentity(Base):
    __tablename__ = "sso_identities"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name="fk_sso_user",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "provider"],
            ["sso_providers.tenant_id", "sso_providers.provider"],
            name="fk_sso_provider",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "provider", "user_id", name="uq_sso_account"),
    )

    tenant_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    # Hash the exact issuer and subject to avoid case folding in MySQL.
    identity_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider: Mapped[str] = mapped_column(String(16))
    user_id: Mapped[str] = mapped_column(String(36))


class SSOPolicy(Base):
    """Presence requires SSO for everyone except this MFA-protected admin."""

    __tablename__ = "sso_policies"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "break_glass_id"],
            ["users.tenant_id", "users.id"],
            name="fk_sso_emergency",
            ondelete="RESTRICT",
        ),
    )

    tenant_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    break_glass_id: Mapped[str] = mapped_column(String(36))
