"""Classify existing documents as confidential and constrain new classifications."""

import sqlalchemy as sa
from sqlalchemy.dialects.mysql import VARCHAR

from alembic import op

revision = "20261130_0004"
down_revision = "20261125_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column(
            "classification",
            sa.String(16).with_variant(
                VARCHAR(16, charset="utf8mb4", collation="utf8mb4_0900_bin"), "mysql"
            ),
            sa.CheckConstraint(
                "classification IN ('public', 'internal', 'confidential')",
                name="ck_documents_classification",
            ),
            nullable=False,
            server_default="confidential",
        ),
    )


def downgrade() -> None:
    op.drop_constraint("ck_documents_classification", "documents", type_="check")
    op.drop_column("documents", "classification")
