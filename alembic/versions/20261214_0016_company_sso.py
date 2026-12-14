"""Company OIDC registrations, identities and required sign-in policy."""

import sqlalchemy as sa

from alembic import op

revision = "20261214_0016"
down_revision = "20261213_0015"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "sso_providers",
        sa.Column(
            "tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), primary_key=True
        ),
        sa.Column("provider", sa.String(16), primary_key=True),
        sa.Column("domain", sa.String(253), nullable=False),
        sa.Column("client_id", sa.String(255), nullable=False),
        sa.Column("encrypted_secret", sa.Text(), nullable=False),
        sa.Column("directory_id", sa.String(36)),
        sa.Column("revision", sa.String(36), nullable=False),
    )
    op.create_table(
        "sso_identities",
        sa.Column("tenant_id", sa.String(36), primary_key=True),
        sa.Column("identity_hash", sa.String(64), primary_key=True),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name="fk_sso_user",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "provider"],
            ["sso_providers.tenant_id", "sso_providers.provider"],
            name="fk_sso_provider",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("tenant_id", "provider", "user_id", name="uq_sso_account"),
    )
    op.create_table(
        "sso_policies",
        sa.Column("tenant_id", sa.String(36), primary_key=True),
        sa.Column("break_glass_id", sa.String(36), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "break_glass_id"],
            ["users.tenant_id", "users.id"],
            name="fk_sso_emergency",
            ondelete="RESTRICT",
        ),
    )


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT COUNT(*) FROM sso_providers")
    ) or op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM sso_policies")):
        raise RuntimeError("Cannot discard active sign-in settings.")
    op.drop_table("sso_policies")
    op.drop_table("sso_identities")
    op.drop_table("sso_providers")
