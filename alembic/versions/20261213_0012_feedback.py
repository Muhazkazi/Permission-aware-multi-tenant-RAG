"""Store tenant feedback and bind ratings to their original request owner."""

import sqlalchemy as sa

from alembic import op

revision = "20261213_0012"
down_revision = "20261213_0011"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "uq_retrieval_feedback_owner",
        "retrieval_audit_logs",
        ["tenant_id", "user_id", "id"],
        unique=True,
    )
    op.create_table(
        "feedback",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(36)),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("vote", sa.String(4)),
        sa.Column("reason", sa.String(20)),
        sa.Column("comment", sa.Text()),
        sa.Column("status", sa.String(12), nullable=False, server_default="new"),
        sa.Column(
            "created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name="fk_feedback_author",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id", "request_id"],
            [
                "retrieval_audit_logs.tenant_id",
                "retrieval_audit_logs.user_id",
                "retrieval_audit_logs.id",
            ],
            name="fk_feedback_request_owner",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("tenant_id", "request_id", name="uq_feedback_rating"),
        sa.CheckConstraint(
            "status IN ('new','reviewed','resolved')", name="ck_feedback_status"
        ),
        sa.CheckConstraint(
            "(kind = 'answer' AND request_id IS NOT NULL AND vote IS NOT NULL "
            "AND vote IN ('up','down')) OR (kind IN ('product','bug') AND "
            "request_id IS NULL AND vote IS NULL AND reason IS NULL "
            "AND comment IS NOT NULL)",
            name="ck_feedback_kind",
        ),
        sa.CheckConstraint(
            "reason IN ('wrong','incomplete','bad_source','too_slow','other')",
            name="ck_feedback_reason",
        ),
    )
    op.create_index("ix_feedback_tenant_time", "feedback", ["tenant_id", "created_at"])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM feedback LIMIT 1")):
        raise RuntimeError("Existing feedback must be preserved.")
    op.drop_table("feedback")
    op.drop_index("uq_retrieval_feedback_owner", table_name="retrieval_audit_logs")
