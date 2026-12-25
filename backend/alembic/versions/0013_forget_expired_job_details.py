"""Erase file names, checksums, typed options and messages from jobs whose files are already deleted

From now on services.jobs.forget() does this when a job expires; this cleans the records that expired before.
Also brings the admin-published Privacy Policy and Terms in line, by replacing exact sentences only (a page
whose wording differs is left alone): job records, the browser-tool sentence, and who operates the service.

Revision ID: 0013
Revises: 0012
"""
import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(r"""
        UPDATE job_files f SET sha256 = NULL,
               original_name = 'file' || coalesce(lower(substring(f.original_name from '\.[A-Za-z0-9]{1,9}$')), '')
          FROM jobs j WHERE j.id = f.job_id AND j.state = 'EXPIRED'""")
    op.execute(r"""
        UPDATE jobs SET error_message = NULL, result_note = NULL, progress = NULL,
               options = CASE WHEN tool_slug = 'workflow' THEN jsonb_build_object(
                   'name', options->'name',
                   'steps', coalesce((SELECT jsonb_agg(jsonb_build_object('tool', s->'tool'))
                                        FROM jsonb_array_elements(CASE WHEN jsonb_typeof(options->'steps') = 'array'
                                                                       THEN options->'steps' ELSE '[]'::jsonb END) s), '[]'::jsonb))
                   ELSE '{}'::jsonb END
         WHERE state = 'EXPIRED'""")
    op.execute("""
        UPDATE job_events e SET message = NULL FROM jobs j
         WHERE j.id = e.job_id AND j.state = 'EXPIRED' AND e.to_state <> 'EXPIRED'""")


    _legal_text()


OLD_JOBS = ("- **Job records**: tool used, status, file name, size, checksum and timestamps. "
            "Kept 30 days for guests and up to 180 days in your account history, then deleted.")
NEW_JOBS = ("- **Job records**: tool used, status, file names, sizes, checksums, the options you chose and timestamps. "
            "When the files are deleted, the file names, checksums and options are erased too; what stays is the tool, "
            "status, file sizes and types, and times, kept 30 days for guests and up to 180 days in your account history, then deleted.")
OLD_BROWSER = ("Browser-based tools (JSON, XML, text, developer tools and image dimensions) process your input on your own device; "
               "that input is not sent to us.")
NEW_BROWSER = ("Tools marked \u201cRuns in your browser\u201d process your input on your own device; that input is not sent to us. "
               "The full list is at the end of this policy.")
OLD_SERVICE = "KnowledgeCrate provides online file utilities \u201cas is\u201d."


def _legal_text() -> None:
    bind = op.get_bind()
    pages = dict(bind.execute(sa.text("SELECT slug, body_markdown FROM content_pages WHERE slug IN ('privacy', 'terms')")).all())
    row = bind.execute(sa.text("SELECT value->>'legal_name' FROM app_settings WHERE key = 'privacy'")).scalar()
    name = (row or "").strip()
    new = {}
    if "privacy" in pages:
        body = pages["privacy"]
        if body.count(OLD_JOBS) == 1:
            body = body.replace(OLD_JOBS, NEW_JOBS)
        if body.count(OLD_BROWSER) == 1:
            body = body.replace(OLD_BROWSER, NEW_BROWSER)
        new["privacy"] = body
    if "terms" in pages and name and pages["terms"].count(OLD_SERVICE) == 1:
        new["terms"] = pages["terms"].replace(
            OLD_SERVICE, f"KnowledgeCrate (knowledgecrate.in) is operated by {name} (\u201cwe\u201d). It provides online file utilities \u201cas is\u201d.")
    for slug, body in new.items():
        if body != pages[slug]:
            bind.execute(sa.text("UPDATE content_pages SET body_markdown = :b, updated_at = now() WHERE slug = :s"), {"b": body, "s": slug})


def downgrade() -> None:
    pass  # erased on purpose; nothing to restore
