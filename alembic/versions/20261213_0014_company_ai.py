"""Default-deny external generation and append-only usage per company."""

import sqlalchemy as sa

from alembic import op
from app.db.ai_usage_ddl_v1 import usage_triggers

revision = "20261213_0014"
down_revision = "20261213_0013"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "tenants",
        sa.Column(
            "allow_external_ai", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.create_table(
        "ai_usage_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("external", sa.Boolean(), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id", "id"],
            [
                "retrieval_audit_logs.tenant_id",
                "retrieval_audit_logs.user_id",
                "retrieval_audit_logs.id",
            ],
            name="fk_ai_usage_request_owner",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_ai_usage_tenant_time", "ai_usage_logs", ["tenant_id", "created_at"]
    )
    for statement in usage_triggers(op.get_bind().dialect.name).values():
        op.execute(statement)


def downgrade():
    raise RuntimeError("Cannot discard company policy or append-only AI usage.")
