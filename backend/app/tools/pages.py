"""Titles and descriptions of the site's own pages (everything that isn't a tool or a category).

The one source for the browser, the pre-rendered HTML and the API: exported to
frontend/src/seo-pages.json by backend/scripts/export_catalogue.py (a test checks it is fresh).
Every route in frontend/src/App.tsx needs an entry here, or nginx answers 404 for it.
"""
from __future__ import annotations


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
