"""Revocable browser sessions, password recovery and multifactor authentication."""

import sqlalchemy as sa

from alembic import op

revision = "20261202_0008"
down_revision = "20261201_0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "tenants",
        sa.Column(
            "require_admin_mfa", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column("users", sa.Column("reset_digest", sa.String(64)))
    op.create_index("ix_users_reset_digest", "users", ["reset_digest"], unique=True)
    op.add_column("users", sa.Column("reset_expires", sa.DateTime()))
    op.add_column("users", sa.Column("totp_secret", sa.String(255)))
    op.add_column(
        "users",
        sa.Column(
            "totp_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column("users", sa.Column("totp_counter", sa.BigInteger()))
    op.add_column("users", sa.Column("recovery_hashes", sa.JSON()))
    op.create_table(
        "login_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("csrf_hash", sa.String(64), nullable=False),
        sa.Column("mfa_verified", sa.Boolean(), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name="fk_login_session_user",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_login_session_account", "login_sessions", ["tenant_id", "user_id"]
    )
    op.create_table(
        "refresh_credentials",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column(
            "family_id",
            sa.String(36),
            sa.ForeignKey("login_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("used", sa.Boolean(), nullable=False),
    )
    op.create_index(
        "ix_refresh_credentials_family_id", "refresh_credentials", ["family_id"]
    )


def downgrade():
    op.drop_table("refresh_credentials")
    op.drop_table("login_sessions")
    op.drop_index("ix_users_reset_digest", table_name="users")
    for column in (
        "reset_digest",
        "reset_expires",
        "totp_enabled",
        "totp_secret",
        "totp_counter",
        "recovery_hashes",
    ):
        op.drop_column("users", column)
    op.drop_column("tenants", "require_admin_mfa")
