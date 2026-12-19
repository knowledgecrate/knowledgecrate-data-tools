"""Refresh tool descriptions that still show their first version

The tools table keeps admin edits, so descriptions improved in the registry never reached rows
created earlier (OCR still said "English" after 17 languages were added). Only rows that still
hold the exact old text are changed.

Revision ID: 0009
Revises: 0008
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

CHANGES = {
    "rearrange-pages": ("Put PDF pages in a new order.",
                        "Drag PDF pages into a new order and drop the ones you don't need."),
    "images-to-pdf": ("Combine JPG, PNG or WebP images into a single PDF.",
                      "Combine any images (JPG, PNG, WebP, HEIC, AVIF, SVG, TIFF, GIF, BMP, ICO) into one PDF."),
    "ocr-pdf": ("Make scanned PDFs searchable with Tesseract OCR (English).",
                "Make scanned PDFs searchable with Tesseract OCR in 18 languages, including 10 Indian languages."),
    "convert-image": ("Convert between JPG, PNG and WebP; batch up to 20 files.",
                      "Convert any image (incl. HEIC, AVIF, TIFF) to JPG, PNG or WebP; batch up to 20 files."),
}


def _swap(old: int, new: int) -> None:
    for slug, text in CHANGES.items():
        op.get_bind().execute(sa.text("UPDATE tools SET short_description = :new WHERE slug = :slug AND short_description = :old"),
                              {"slug": slug, "old": text[old], "new": text[new]})


def upgrade() -> None:
    _swap(0, 1)


def downgrade() -> None:
    _swap(1, 0)
