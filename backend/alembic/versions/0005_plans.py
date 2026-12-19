"""paid plans: plans, prepaid passes (plan_grants), plan requests, job priority, plans.manage

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
PRO_LIMITS = {"daily_jobs": 200, "max_upload_mb": 200, "max_files_per_job": 20, "retention_minutes": 1440,
              "ocr_max_pages": 200, "priority": True}
PRO_FEATURES = ["200 file jobs a day", "Uploads up to 200 MB", "Results kept for 24 hours",
                "OCR up to 200 pages", "Priority in the processing queue"]


def upgrade() -> None:
    op.add_column("jobs", sa.Column("priority", sa.Boolean(), server_default=sa.false(), nullable=False))
    plans = op.create_table(
        "plans",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("slug", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.String(300), nullable=False, server_default=""),
        sa.Column("price_month_paise", sa.Integer),
        sa.Column("price_year_paise", sa.Integer),
        sa.Column("limits", postgresql.JSONB, nullable=False),
        sa.Column("features", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="0"),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "plan_grants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("plan_id", sa.Integer, sa.ForeignKey("plans.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("starts_at", TS, nullable=False),
        sa.Column("ends_at", TS, nullable=False),
        sa.Column("period", sa.String(10), nullable=False),
        sa.Column("source", sa.String(20), nullable=False, server_default="manual"),
        sa.Column("amount_paise", sa.Integer),
        sa.Column("reference", sa.String(200)),
        sa.Column("granted_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("revoked_at", TS),
        sa.Column("revoked_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("revoke_reason", sa.String(300)),
        sa.Column("reminded_at", TS),
        sa.Column("expired_notified_at", TS),
        sa.CheckConstraint("ends_at > starts_at", name="ck_plan_grants_period"),
    )
    op.create_index("ix_plan_grants_user_ends", "plan_grants", ["user_id", "ends_at"])
    op.create_table(
        "plan_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plan_id", sa.Integer, sa.ForeignKey("plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("period", sa.String(10), nullable=False),
        sa.Column("message", sa.String(500)),
        sa.Column("status", sa.String(12), nullable=False, server_default="open"),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("resolved_at", TS),
        sa.Column("resolved_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    op.create_index("ix_plan_requests_user_id", "plan_requests", ["user_id"])
    op.bulk_insert(plans, [{"slug": "pro", "name": "Pro", "description": "For people who process files every day.",
                            "price_month_paise": 9900, "price_year_paise": 99900, "limits": PRO_LIMITS,
                            "features": PRO_FEATURES, "active": True, "sort_order": 1}])
    perms = sa.table("admin_permissions", sa.column("code", sa.String), sa.column("description", sa.String))
    op.bulk_insert(perms, [{"code": "plans.manage", "description": "Plans, prices, plan requests; grant and revoke passes"}])
    op.execute(sa.text(
        "INSERT INTO role_permissions (role_id, permission_id) SELECT r.id, p.id FROM admin_roles r, admin_permissions p "
        "WHERE r.name = 'admin' AND p.code = 'plans.manage'"))


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM admin_permissions WHERE code = 'plans.manage')")
    op.execute("DELETE FROM admin_permissions WHERE code = 'plans.manage'")
    op.drop_table("plan_requests")
    op.drop_table("plan_grants")
    op.drop_table("plans")
    op.drop_column("jobs", "priority")
