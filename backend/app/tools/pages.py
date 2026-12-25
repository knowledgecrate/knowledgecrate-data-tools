"""Titles and descriptions of the site's own pages (everything that isn't a tool or a category).

The one source for the browser, the pre-rendered HTML and the API: exported to
frontend/src/seo-pages.json by backend/scripts/export_catalogue.py (a test checks it is fresh).
Every route in frontend/src/App.tsx needs an entry here, or nginx answers 404 for it.
"""
from __future__ import annotations

from app.content import GUIDES, GUIDES_INDEX, HINDI, HINDI_INDEX, SITE_PAGES


def _p(title: str, description: str, noindex: bool = False) -> dict:
    return {"title": title, "description": description, "noindex": noindex}


PAGES: dict[str, dict] = {
    "/": _p("KnowledgeCrate — Free online PDF, image, JSON & XML tools",
            "Merge, split and compress PDFs, convert Office files and images, format JSON and XML. Fast, free and private: files auto-delete after 60 minutes."),
    "/tools": _p("All tools", "Browse every KnowledgeCrate tool: PDF, image, JSON, XML, converters, developer and text utilities."),
    "/workflows": _p("Workflows: chain file tools in one run",
                     "Chain file tools into one run: compress, watermark, add page numbers and protect a PDF, or resize and convert a batch of images, with one download."),
    "/developers": _p("KnowledgeCrate API for developers",
                      "Convert, compress and process files from your own programs with a personal API key: Word to PDF, merge, OCR and more."),
    "/pricing": _p("Pricing", "KnowledgeCrate is free to use. Pro gives you more file jobs, bigger uploads, longer storage and priority processing."),
    "/privacy": _p("Privacy Policy", "How KnowledgeCrate collects, uses, protects and deletes personal data."),
    "/cookies": _p("Cookie Policy", "The cookies and similar technologies KnowledgeCrate uses and how to control them."),
    "/terms": _p("Terms of Use", "The rules for using KnowledgeCrate."),
    "/security": _p("Security", "How KnowledgeCrate protects your files and data."),
    "/privacy-request": _p("Your privacy rights", "Exercise your data protection rights or raise a grievance."),
    # Not for search engines
    "/login": _p("Sign in", "Sign in to KnowledgeCrate", True),
    "/register": _p("Create your account", "Create your KnowledgeCrate account", True),
    "/verify": _p("Verify your email", "Verify your email address", True),
    "/auth/magic": _p("Sign in", "Sign in to KnowledgeCrate", True),
    "/auth/reset": _p("Reset your password", "Reset your KnowledgeCrate password", True),
    "/forgot-password": _p("Forgot password", "Reset your KnowledgeCrate password", True),
    "/account": _p("Your account", "Manage your KnowledgeCrate account", True),
    "/admin": _p("Admin", "KnowledgeCrate administration", True),
    "/q": _p("Open a protected QR code", "Enter the password to read a password-protected QR code.", True),
    "/404": _p("Page not found", "This page does not exist.", True),
}

# Search titles from the content pack, used exactly as written (no " | KnowledgeCrate" added)
for _path, _text in SITE_PAGES.items():
    PAGES[_path] = {**PAGES[_path], "title": _text["seo_title"], "description": _text["seo_description"], "exact": True}

# Guides (app/content): rendered from their own text, so they carry a "kind" the generic page loop skips
PAGES["/guides"] = {**_p(GUIDES_INDEX["seo_title"], GUIDES_INDEX["seo_description"]), "exact": True, "kind": "guides"}
for _g in GUIDES:
    PAGES[_g["path"]] = {**_p(_g["seo_title"], _g["seo_description"]), "exact": True, "kind": "guide"}

# Hindi pages (app/content; empty until a fluent reader has checked the text): the same tools with Hindi text
if HINDI:
    PAGES["/hi"] = {**_p(HINDI_INDEX["seo_title"], HINDI_INDEX["seo_description"]), "exact": True, "kind": "hindi-index", "lang": "hi"}
for _h in HINDI.values():
    PAGES[_h["path"]] = {**_p(_h["seo_title"], _h["seo_description"]), "exact": True, "kind": "hindi", "lang": "hi",
                         "english": _h["english_path"]}

# hreflang: each English tool page and its Hindi version name each other; x-default is the English page
ALTERNATES: dict[str, tuple[tuple[str, str], ...]] = {}
for _h in HINDI.values():
    ALTERNATES[_h["english_path"]] = ALTERNATES[_h["path"]] = (
        ("en", _h["english_path"]), ("hi", _h["path"]), ("x-default", _h["english_path"]))


def lastmod_dates() -> dict[str, str]:
    """Sitemap <lastmod>: only pages whose main text comes from app/content, which records when it changed.
    Other pages get no date (the build or deploy date would be made up)."""
    from app.content import CATEGORIES, SITE_PAGES, TOOLS, content_date
    from app.tools.registry import TOOLS as REGISTRY
    out = {t.path: content_date(TOOLS[t.slug]) for t in REGISTRY if t.slug in TOOLS}
    out |= {f"/{slug}": content_date(c) for slug, c in CATEGORIES.items()}
    out |= {p: content_date(t) for p, t in SITE_PAGES.items()}
    out |= {g["path"]: content_date(g) for g in GUIDES}
    if GUIDES:
        out["/guides"] = max(out[g["path"]] for g in GUIDES)
    out |= {h["path"]: content_date(h) for h in HINDI.values()}
    if HINDI:
        out["/hi"] = max(out[h["path"]] for h in HINDI.values())
    return out
