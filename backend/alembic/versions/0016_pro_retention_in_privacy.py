"""Say in the admin-published Privacy Policy that results are kept longer on Pro

Replaces one exact phrase only (a page worded differently is left alone), with the Pro plan's retention as it
is in the database now. The built-in policy and the footer read the live value from /api/v1/site instead.

Revision ID: 0016
Revises: 0015
"""
import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

OLD = "results are deleted 60 minutes after processing (or immediately"


def _kept_for(minutes: int) -> str:  # same wording as frontend/src/lib/plans.ts keptFor
    if minutes % 60 or minutes <= 60:
        return f"{minutes} minutes"
    if minutes <= 2 * 1440 or minutes % 1440:
        return f"{minutes // 60} hours"
    return f"{minutes // 1440} days"


def _new(bind) -> str | None:
    pro = bind.execute(sa.text("SELECT (limits->>'retention_minutes')::int FROM plans WHERE slug = 'pro'")).scalar()
    if not pro or pro == 60:
        return None
    return f"results are deleted 60 minutes after processing, or {_kept_for(pro)} after processing on Pro (or immediately"


def upgrade() -> None:
    bind = op.get_bind()
    new = _new(bind)
    body = bind.execute(sa.text("SELECT body_markdown FROM content_pages WHERE slug = 'privacy'")).scalar()
    if new and body and body.count(OLD) == 1:
        bind.execute(sa.text("UPDATE content_pages SET body_markdown = :b, updated_at = now() WHERE slug = 'privacy'"),
                     {"b": body.replace(OLD, new)})


def downgrade() -> None:
    bind = op.get_bind()
    new = _new(bind)
    body = bind.execute(sa.text("SELECT body_markdown FROM content_pages WHERE slug = 'privacy'")).scalar()
    if new and body and body.count(new) == 1:
        bind.execute(sa.text("UPDATE content_pages SET body_markdown = :b, updated_at = now() WHERE slug = 'privacy'"),
                     {"b": body.replace(new, OLD)})
