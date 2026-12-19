"""job result note (e.g. compress-to-target outcome)

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("result_note", sa.String(500)))


def downgrade() -> None:
    op.drop_column("jobs", "result_note")
