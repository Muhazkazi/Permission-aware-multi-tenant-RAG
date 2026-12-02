"""Company status, login slugs, invitations and immutable management events."""

import sqlalchemy as sa

from alembic import op
from app.db.admin_audit_ddl_v1 import admin_audit_triggers

revision = "20261201_0007"
down_revision = "20261130_0006"
branch_labels = None
depends_on = None


def membership_role_fk(ondelete: str) -> None:
    with op.batch_alter_table("user_roles") as batch:
        name = "fk_user_roles_tenant_role"
        batch.drop_constraint(name, type_="foreignkey")
        batch.create_foreign_key(
            name,
            "roles",
            ["tenant_id", "role_id"],
            ["tenant_id", "id"],
            ondelete=ondelete,
        )


def upgrade() -> None:
    dialect = op.get_context().dialect.name
    # A constant default lets SQLite add a non-null column to a populated parent
    # table without rebuilding it while foreign keys are enabled.
    op.add_column(
        "tenants",
        sa.Column(
            "slug", sa.String(63), nullable=False, server_default="legacy-company"
        ),
    )
    op.execute("UPDATE tenants SET slug = id")
    if dialect == "mysql":
        op.alter_column(
            "tenants",
            "slug",
            existing_type=sa.String(63),
            existing_nullable=False,
            server_default=None,
        )
    op.create_index("ix_tenants_slug", "tenants", ["slug"], unique=True)
    op.add_column(
        "tenants",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    membership_role_fk("RESTRICT")
    op.create_table(
        "invitations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(36),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("first_admin", sa.Boolean(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("tenant_id", "email", name="uq_invitation_recipient"),
    )
    op.create_table(
        "admin_audit_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(36),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("actor", sa.String(255), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("target", sa.String(128), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index(
        "ix_admin_audit_tenant_time", "admin_audit_logs", ["tenant_id", "created_at"]
    )
    for statement in admin_audit_triggers(dialect).values():
        op.execute(statement)


def downgrade() -> None:
    op.drop_table("admin_audit_logs")
    op.drop_table("invitations")
    membership_role_fk("CASCADE")
    op.drop_index("ix_tenants_slug", table_name="tenants")
    op.drop_column("tenants", "slug")
    op.drop_column("tenants", "is_active")
