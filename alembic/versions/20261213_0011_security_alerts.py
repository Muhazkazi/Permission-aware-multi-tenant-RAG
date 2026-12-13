"""Persist dropped results without retaining payloads."""

import sqlalchemy as sa

from alembic import op
from app.db.security_ddl_v1 import security_triggers

revision = "20261213_0011"
down_revision = "20261212_0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "security_alerts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("reason", sa.String(64), nullable=False),
        sa.Column("point_id", sa.String(72), nullable=False),
        sa.Column("chunk_id", sa.String(36)),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name="fk_security_alert_user",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_security_alert_tenant_time", "security_alerts", ["tenant_id", "created_at"]
    )
    for statement in security_triggers(op.get_bind().dialect.name):
        op.execute(statement)


def downgrade():
    raise RuntimeError("Security alert history must be preserved.")
