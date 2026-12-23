"""Email automation: one mailbox per account, rules that run a saved workflow, and a 7-day activity log

Revision ID: 0011
Revises: 0010
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "mail_connections",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("host", sa.String(253), nullable=False),
        sa.Column("port", sa.Integer, nullable=False, server_default="993"),
        sa.Column("username", sa.String(254), nullable=False),
        sa.Column("password_enc", sa.String(1000), nullable=False),
        sa.Column("folder", sa.String(200), nullable=False, server_default="INBOX"),
        sa.Column("uidvalidity", sa.BigInteger),
        sa.Column("last_uid", sa.BigInteger),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("next_check_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("last_checked_at", TS),
        sa.Column("last_ok_at", TS),
        sa.Column("last_error", sa.String(300)),
        sa.Column("failures", sa.Integer, nullable=False, server_default="0"),
        sa.Column("auth_failures", sa.Integer, nullable=False, server_default="0"),
        sa.Column("disabled_at", TS),
        sa.Column("disabled_reason", sa.String(200)),
    )
    op.create_index("ix_mail_connections_due", "mail_connections", ["next_check_at"], postgresql_where=sa.text("disabled_at IS NULL"))
    op.create_table(
        "mail_rules",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("from_contains", sa.String(500), nullable=False, server_default=""),
        sa.Column("subject_contains", sa.String(500), nullable=False, server_default=""),
        sa.Column("source", sa.String(12), nullable=False, server_default="attachments"),
        sa.Column("workflow_id", UUID, sa.ForeignKey("workflows.id", ondelete="SET NULL")),
        sa.Column("send_results", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("last_matched_at", TS),
    )
    op.create_index("ix_mail_rules_user_id", "mail_rules", ["user_id"])
    op.create_table(
        "mail_runs",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rule_id", UUID, sa.ForeignKey("mail_rules.id", ondelete="SET NULL")),
        sa.Column("rule_name", sa.String(80), nullable=False),
        sa.Column("sender", sa.String(254), nullable=False, server_default=""),
        sa.Column("subject", sa.String(200), nullable=False, server_default=""),
        sa.Column("received_at", TS),
        sa.Column("files", sa.Integer, nullable=False, server_default="0"),
        sa.Column("job_id", UUID),
        sa.Column("status", sa.String(12), nullable=False, server_default="queued"),
        sa.Column("detail", sa.String(300)),
        sa.Column("notice", sa.String(12), nullable=False, server_default="none"),
        sa.Column("notice_attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("next_notice_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_mail_runs_user_id", "mail_runs", ["user_id"])
    op.create_index("ix_mail_runs_open", "mail_runs", ["id"],
                    postgresql_where=sa.text("status = 'queued' OR notice = 'pending'"))


def downgrade() -> None:
    op.drop_table("mail_runs")
    op.drop_table("mail_rules")
    op.drop_table("mail_connections")
