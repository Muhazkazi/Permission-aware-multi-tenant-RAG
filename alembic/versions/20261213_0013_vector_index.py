"""Persist semantic collection routing and fence interrupted builds."""

import sqlalchemy as sa

from alembic import op

revision = "20261213_0013"
down_revision = "20261213_0012"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "vector_index",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("base", sa.String(255), nullable=False),
        sa.Column("revision", sa.String(40), nullable=False),
        sa.Column("active", sa.String(64)),
        sa.Column("building", sa.String(64)),
        sa.Column("run_id", sa.String(36)),
        sa.CheckConstraint("id = 1", name="ck_vector_index_singleton"),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM vector_index")):
        raise RuntimeError("Cannot discard semantic index routing or progress.")
    op.drop_table("vector_index")
