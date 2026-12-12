"""Document access approvals, single-admin reasons and retryable vector sync."""

import sqlalchemy as sa

from alembic import op

revision = "20261212_0009"
down_revision = "20261202_0008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "documents",
        sa.Column(
            "acl_sync_pending", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column("admin_audit_logs", sa.Column("self_grant_reason", sa.String(500)))
    op.create_table(
        "document_approvals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("document_id", sa.String(36), nullable=False),
        sa.Column("requester_id", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("value", sa.String(36), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["documents.tenant_id", "documents.id"],
            name="fk_document_approval_document",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "requester_id"],
            ["users.tenant_id", "users.id"],
            name="fk_document_approval_requester",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "document_id",
            "requester_id",
            "kind",
            "value",
            name="uq_document_approval_change",
        ),
    )


def downgrade():
    # Removing the reason column would erase part of the immutable audit trail.
    raise RuntimeError("Document management audit history is append-only.")
