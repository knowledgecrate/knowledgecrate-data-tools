"""Short tool lines without program names, and Compress image's new size-in-KB mode

The catalogue copies each tool's short line into the database once and never overwrites it, so an admin's
edit survives. This replaces a line only while it is still the old built-in text, word for word.

Revision ID: 0014
Revises: 0013
"""
import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

LINES = [  # slug, old built-in line, new built-in line
    ("compress-pdf", "Reduce PDF file size with Ghostscript while keeping it readable.",
     "Reduce PDF file size while keeping it readable, or shrink it to an exact size such as 200 KB."),
    ("compress-image", "Shrink JPG, PNG and WebP files with adjustable quality.",
     "Shrink JPG, PNG and WebP files by quality, or to an exact size in KB for upload forms."),
    ("word-to-pdf", "Convert DOCX, DOC, ODT and RTF documents to PDF with LibreOffice.",
     "Convert DOCX, DOC, ODT and RTF documents to PDF that looks the same on every device."),
    ("ocr-pdf", "Make scanned PDFs searchable with Tesseract OCR in 18 languages, including 10 Indian languages.",
     "Make scanned PDFs searchable and copyable in 18 languages, including Hindi and 9 more Indian languages."),
]


def _swap(frm: int, to: int) -> None:
    q = sa.text("UPDATE tools SET short_description = :new WHERE slug = :slug AND short_description = :old")
    for row in LINES:
        op.get_bind().execute(q, {"slug": row[0], "old": row[frm], "new": row[to]})


def upgrade() -> None:
    _swap(1, 2)


def downgrade() -> None:
    _swap(2, 1)
