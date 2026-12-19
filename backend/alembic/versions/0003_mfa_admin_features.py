"""admin MFA, recovery codes, MFA challenges, hash-based IP rules, editable roles, new permissions

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

NEW_PERMS = {
    "security.manage": "IP block/allow rules, other users' sessions",
    "email.manage": "Email templates, notification rules, test emails",
    "system.view": "Worker/queue status, cache status, application logs",
    "system.manage": "Clear caches and reset quotas",
    "seo.manage": "SEO titles, descriptions and noindex per page",
}
GRANTS = {"admin": list(NEW_PERMS), "editor": ["seo.manage"], "auditor": ["system.view"], "support": ["system.view"]}


def upgrade() -> None:
    op.add_column("users", sa.Column("mfa_secret_enc", sa.String(255)))
    op.add_column("users", sa.Column("mfa_enabled_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("mfa_last_step", sa.BigInteger()))
    op.add_column("user_sessions", sa.Column("mfa_verified_at", sa.DateTime(timezone=True)))

    op.create_table(
        "mfa_recovery_codes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_mfa_recovery_codes_user_id", "mfa_recovery_codes", ["user_id"])
    op.create_table(
        "mfa_challenges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_mfa_challenges_user_id", "mfa_challenges", ["user_id"])

    op.alter_column("ip_rules", "cidr", nullable=True)
    op.add_column("ip_rules", sa.Column("ip_hash", sa.String(64)))
    op.add_column("ip_rules", sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.create_index("ix_ip_rules_ip_hash", "ip_rules", ["ip_hash"])
    op.create_check_constraint("ip_rules_target", "ip_rules", "cidr IS NOT NULL OR ip_hash IS NOT NULL")

    op.add_column("admin_roles", sa.Column("is_builtin", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("UPDATE admin_roles SET is_builtin = true WHERE name IN ('admin','editor','support','auditor')")

    perms = sa.table("admin_permissions", sa.column("code", sa.String), sa.column("description", sa.String))
    op.bulk_insert(perms, [{"code": c, "description": d} for c, d in NEW_PERMS.items()])
    for role, codes in GRANTS.items():
        for code in codes:
            op.execute(sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT r.id, p.id FROM admin_roles r, admin_permissions p WHERE r.name = :r AND p.code = :c "
                "ON CONFLICT DO NOTHING").bindparams(r=role, c=code))


def downgrade() -> None:
    op.execute("DELETE FROM admin_permissions WHERE code IN ('security.manage','email.manage','system.view','system.manage','seo.manage')")
    op.drop_column("admin_roles", "is_builtin")
    op.drop_constraint("ip_rules_target", "ip_rules")
    op.drop_index("ix_ip_rules_ip_hash", "ip_rules")
    op.drop_column("ip_rules", "created_by")
    op.drop_column("ip_rules", "ip_hash")
    op.execute("DELETE FROM ip_rules WHERE cidr IS NULL")
    op.alter_column("ip_rules", "cidr", nullable=False)
    op.drop_table("mfa_challenges")
    op.drop_table("mfa_recovery_codes")
    op.drop_column("user_sessions", "mfa_verified_at")
    op.drop_column("users", "mfa_last_step")
    op.drop_column("users", "mfa_enabled_at")
    op.drop_column("users", "mfa_secret_enc")
