"""Shared quota and leased upload operations. Bootstrap from primary and disk."""

import sqlalchemy as sa

from alembic import op

revision = "20261213_0015"
down_revision = "20261213_0014"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "quota_counters",
        sa.Column("scope", sa.String(40), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), unique=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("initialized", sa.Boolean(), nullable=False),
        sa.Column("slots", sa.Integer(), nullable=False),
        sa.Column("documents", sa.Integer(), nullable=False),
        sa.Column("used_bytes", sa.BigInteger(), nullable=False),
        sa.Column("reserved_bytes", sa.BigInteger(), nullable=False),
        sa.Column("uploads", sa.Integer(), nullable=False),
        sa.Column("queries", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "slots >= 0 AND documents >= 0 AND used_bytes >= 0 AND reserved_bytes >= 0",
            name="ck_quota_nonnegative",
        ),
    )
    op.create_table(
        "upload_reservations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False
        ),
        sa.Column("storage_key", sa.String(512), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("expires", sa.DateTime()),
        sa.Column("created", sa.DateTime(), nullable=False),
        sa.Column("charge", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "state IN ('receiving','queued','processing','stored','released')",
            name="ck_reservation_state",
        ),
    )
    op.create_index(
        "ix_reservation_expiry", "upload_reservations", ["state", "expires"]
    )


def downgrade():
    raise RuntimeError("Cannot discard active storage charges and leases.")
