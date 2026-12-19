"""API keys for the jobs API, jobs.api_key_id, API daily limit for Pro

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "api_keys",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("prefix", sa.String(16), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("last_used_at", TS),
        sa.Column("revoked_at", TS),
    )
    op.create_index("ix_api_keys_user_id", "api_keys", ["user_id"])
    op.add_column("jobs", sa.Column("api_key_id", postgresql.UUID(as_uuid=True),
                                    sa.ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_jobs_api_key_id", "jobs", ["api_key_id"])
    op.execute("""UPDATE plans SET limits = limits || '{"api_daily_jobs": 500}'::jsonb
                  WHERE slug = 'pro' AND NOT limits ? 'api_daily_jobs'""")


def downgrade() -> None:
    op.execute("UPDATE plans SET limits = limits - 'api_daily_jobs'")
    op.drop_index("ix_jobs_api_key_id", "jobs")
    op.drop_column("jobs", "api_key_id")
    op.drop_index("ix_api_keys_user_id", "api_keys")
    op.drop_table("api_keys")
