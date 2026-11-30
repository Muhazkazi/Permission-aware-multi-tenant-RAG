"""Allow direct tenant-scoped document read grants to users."""

import sqlalchemy as sa

from alembic import op

revision = "20261130_0005"
down_revision = "20261130_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_user_permissions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("document_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("permission", sa.String(20), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["documents.tenant_id", "documents.id"],
            name="fk_document_user_permissions_tenant_document",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name="fk_document_user_permissions_tenant_user",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "document_id",
            "user_id",
            name="uq_document_user_permissions_tenant_document_user",
        ),
        sa.CheckConstraint(
            "permission = 'read'", name="ck_document_user_permissions_read_only"
        ),
    )
    op.create_index(
        "ix_document_user_permissions_tenant_user",
        "document_user_permissions",
        ["tenant_id", "user_id"],
    )


def downgrade() -> None:
    op.drop_table("document_user_permissions")
