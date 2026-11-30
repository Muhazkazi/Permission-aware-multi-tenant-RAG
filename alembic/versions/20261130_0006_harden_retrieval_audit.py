"""Store the submitted query and protect retrieval audit rows against mutation."""

import sqlalchemy as sa

from alembic import op
from app.db.audit_triggers_v1 import audit_triggers

revision = "20261130_0006"
down_revision = "20261130_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for statement in audit_triggers(op.get_context().dialect.name).values():
        op.execute(statement)
    op.add_column(
        "retrieval_audit_logs", sa.Column("query_text", sa.Text(), nullable=True)
    )


def downgrade() -> None:
    for name in audit_triggers(op.get_context().dialect.name):
        op.execute(f"DROP TRIGGER {name}")
    op.drop_column("retrieval_audit_logs", "query_text")
