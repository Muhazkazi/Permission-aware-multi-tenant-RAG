"""Keep expiring content separate from immutable history and fence closure."""

import sqlalchemy as sa

from alembic import op

revision = "20261214_0017"
down_revision = "20261214_0016"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tenants", sa.Column("closure_state", sa.String(12), nullable=True))
    op.create_table(
        "retained_queries",
        sa.Column("request_id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id", "request_id"],
            [
                "retrieval_audit_logs.tenant_id",
                "retrieval_audit_logs.user_id",
                "retrieval_audit_logs.id",
            ],
            name="fk_query_owner",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_query_expiry", "retained_queries", ["tenant_id", "created_at"])


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT COUNT(*) FROM retained_queries")
    ) or op.get_bind().scalar(
        sa.text("SELECT COUNT(*) FROM tenants WHERE closure_state IS NOT NULL")
    ):
        raise RuntimeError("Cannot discard retained queries or closure state.")
    op.drop_table("retained_queries")
    op.drop_column("tenants", "closure_state")
