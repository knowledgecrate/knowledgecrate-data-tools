"""Invoices for paid passes (GST tax invoices or receipts), numbered per financial year; billing details on plan requests

Revision ID: 0012
Revises: 0011
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "invoices",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("number", sa.String(16), nullable=False, unique=True),
        sa.Column("fy", sa.String(5), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("grant_id", UUID, sa.ForeignKey("plan_grants.id", ondelete="SET NULL"), unique=True),
        sa.Column("issued_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("total_paise", sa.Integer, nullable=False),
        sa.Column("data", postgresql.JSONB, nullable=False),
        sa.Column("issued_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("cancelled_at", TS),
        sa.Column("cancelled_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("cancel_reason", sa.String(300)),
    )
    op.create_index("ix_invoices_user_id", "invoices", ["user_id"])
    op.create_table(
        "invoice_counters",
        sa.Column("fy", sa.String(5), primary_key=True),
        sa.Column("last", sa.Integer, nullable=False),
    )
    for col, n in (("bill_name", 200), ("bill_state", 2), ("bill_gstin", 15), ("bill_address", 500)):
        op.add_column("plan_requests", sa.Column(col, sa.String(n)))


def downgrade() -> None:
    for col in ("bill_name", "bill_state", "bill_gstin", "bill_address"):
        op.drop_column("plan_requests", col)
    op.drop_table("invoice_counters")
    op.drop_index("ix_invoices_user_id", table_name="invoices")
    op.drop_table("invoices")
