"""Search titles, descriptions and intro lines for tools and categories.

The text comes from the owner's content pack (app/content). Titles there are written to be used exactly
as they are, without " | KnowledgeCrate", so search results don't cut them off; every title here is final.
A tool or category without one gets "<name> – Free Online, No Sign-up | KnowledgeCrate".
"""
from __future__ import annotations

from app.content import CATEGORIES as PACK_CATEGORIES
from app.content import TOOLS as PACK_TOOLS

SUFFIX = " | KnowledgeCrate"

# Tools the pack doesn't cover yet (added after it was written).
EXTRA: dict[str, dict] = {
    "exam-photo-signature": {
        "seo_title": "Photo and Signature Resizer for Exam Forms – Exact cm and KB",
        "seo_description": "Resize your photo or signature to the size in cm and the KB range an exam form asks for, such as 10–20 KB. Free.",
    },
}
TOOL_TEXT: dict[str, dict] = {**PACK_TOOLS, **EXTRA}


def fallback_title(name: str) -> str:
    return f"{name} – Free Online, No Sign-up{SUFFIX}"


def title_for(slug: str, name: str) -> str:
    return TOOL_TEXT.get(slug, {}).get("seo_title") or fallback_title(name)


def description_for(slug: str, short: str) -> str:
    return TOOL_TEXT.get(slug, {}).get("seo_description") or short


# Long category lists are shown in groups by task. Every tool of the category must be in exactly one group (a test checks).
GROUPS: dict[str, list[tuple[str, list[str]]]] = {
    "pdf": [
        ("Pages: combine, split and arrange", ["merge-pdf", "split-pdf", "extract-pages", "delete-pages", "rearrange-pages",
                                               "insert-pages", "rotate-pdf", "resize-pdf"]),
        ("Edit, sign and mark", ["sign-pdf", "stamp-pdf", "watermark-pdf", "page-numbers-pdf", "redact-pdf"]),
        ("Size and security", ["compress-pdf", "protect-pdf", "unlock-pdf"]),
        ("Convert and read text", ["pdf-to-word", "pdf-to-excel", "pdf-to-powerpoint", "pdf-to-images", "pdf-to-text", "ocr-pdf",
                                   "images-to-pdf", "jpg-to-pdf", "png-to-pdf"]),
    ],
    "image": [
        ("Size for forms and upload limits", ["resize-image", "compress-image", "exam-photo-signature", "crop-image", "image-dimensions"]),
        ("Convert formats", ["convert-image", "jpg-to-png", "png-to-jpg", "webp-converter", "image-to-pdf", "ico-generator", "favicon-generator"]),
        ("Edit", ["remove-background", "add-text-to-image", "rotate-image"]),
    ],
}


def category_text(slug: str, name: str, description: str) -> dict:
    """An admin's rename or new description (name/description differ from the code's) wins over the written title."""
    from app.tools.registry import CATEGORIES

    code = next((c for c in CATEGORIES if c["slug"] == slug), None)
    t = PACK_CATEGORIES.get(slug, {})
    renamed = code is None or name != code["name"]
    retold = code is None or description != code["description"]
    return {"title": fallback_title(name).replace("Free Online,", "Free Online Tools,") if renamed or not t.get("seo_title") else t["seo_title"],
            "seo_description": description if retold or not t.get("seo_description") else t["seo_description"],
            "about": t.get("about", []), "faqs": t.get("faqs", []),
            "groups": [{"name": g, "tools": s} for g, s in GROUPS.get(slug, [])]}
