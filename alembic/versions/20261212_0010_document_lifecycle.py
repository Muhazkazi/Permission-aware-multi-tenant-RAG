"""Durable upload and cleanup work on the document row, preserving legacy IDs."""

import sqlalchemy as sa

from alembic import op

revision = "20261212_0010"
down_revision = "20261212_0009"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "documents",
        sa.Column(
            "status",
            sa.String(16),
            sa.CheckConstraint(
                "status IN ('queued','processing','ready','failed','deleted')",
                name="ck_documents_status",
            ),
            nullable=False,
            server_default="ready",
        ),
    )
    op.add_column("documents", sa.Column("work_at", sa.DateTime()))
    op.add_column("documents", sa.Column("work_token", sa.String(36)))
    op.create_index("ix_documents_work_at", "documents", ["work_at", "id"])


def downgrade():
    # Old code would authorize tombstones and partially indexed uploads.
    if op.get_bind().scalar(
        sa.text("SELECT 1 FROM documents WHERE status <> 'ready' LIMIT 1")
    ):
        raise RuntimeError(
            "Cannot remove lifecycle protection from non-ready documents."
        )
    op.drop_index("ix_documents_work_at", table_name="documents")
    if op.get_context().dialect.name == "mysql":
        op.drop_constraint("ck_documents_status", "documents", type_="check")
    for column in ("work_token", "work_at", "status"):
        op.drop_column("documents", column)
