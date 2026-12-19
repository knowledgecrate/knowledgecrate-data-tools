"""seed RBAC roles and permissions

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

PERMS = {
    "dashboard.view": "View admin dashboard and health",
    "jobs.view": "View jobs (no file names or contents)",
    "jobs.manage": "Cancel jobs",
    "users.view": "View users",
    "users.manage": "Enable/disable users",
    "catalogue.manage": "Tool visibility, order and copy",
    "settings.view": "View settings",
    "settings.manage": "Change limits, registration and privacy settings",
    "content.manage": "Pages, FAQs, announcements, branding",
    "analytics.manage": "Analytics configuration (GA4, Umami)",
    "audit.view": "View audit log",
    "privacy.manage": "Handle data-subject / grievance requests",
}
ROLES = {
    "admin": ("Full administration (not super-admin-only actions)", list(PERMS)),
    "editor": ("Website content and tool catalogue", ["dashboard.view", "catalogue.manage", "content.manage", "settings.view"]),
    "support": ("User support and privacy requests", ["dashboard.view", "jobs.view", "jobs.manage", "users.view", "privacy.manage"]),
    "auditor": ("Read-only oversight", ["dashboard.view", "jobs.view", "users.view", "settings.view", "audit.view"]),
}


def upgrade() -> None:
    perms = sa.table("admin_permissions", sa.column("id", sa.Integer), sa.column("code", sa.String), sa.column("description", sa.String))
    roles = sa.table("admin_roles", sa.column("id", sa.Integer), sa.column("name", sa.String), sa.column("description", sa.String))
    rp = sa.table("role_permissions", sa.column("role_id", sa.Integer), sa.column("permission_id", sa.Integer))
    codes = list(PERMS)
    op.bulk_insert(perms, [{"id": i + 1, "code": c, "description": PERMS[c]} for i, c in enumerate(codes)])
    op.bulk_insert(roles, [{"id": i + 1, "name": n, "description": d} for i, (n, (d, _)) in enumerate(ROLES.items())])
    rows = []
    for ri, (_, (_, pl)) in enumerate(ROLES.items()):
        rows += [{"role_id": ri + 1, "permission_id": codes.index(p) + 1} for p in pl]
    op.bulk_insert(rp, rows)
    op.execute("SELECT setval(pg_get_serial_sequence('admin_permissions','id'), (SELECT max(id) FROM admin_permissions))")
    op.execute("SELECT setval(pg_get_serial_sequence('admin_roles','id'), (SELECT max(id) FROM admin_roles))")


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions")
    op.execute("DELETE FROM admin_roles")
    op.execute("DELETE FROM admin_permissions")
