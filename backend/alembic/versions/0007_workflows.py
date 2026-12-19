"""Saved workflows, job progress, quota reservations for several jobs at once

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "workflows",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("steps", postgresql.JSONB, nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("last_run_at", TS),
    )
    op.create_index("ix_workflows_user_id", "workflows", ["user_id"])
    op.add_column("jobs", sa.Column("progress", sa.String(120), nullable=True))
    op.add_column("quota_reservations", sa.Column("units", sa.Integer, nullable=False, server_default="1"))


def downgrade() -> None:
    op.drop_column("quota_reservations", "units")
    op.drop_column("jobs", "progress")
    op.drop_index("ix_workflows_user_id", "workflows")
    op.drop_table("workflows")
