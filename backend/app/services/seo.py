"""Page titles and descriptions for crawlers, without a frontend rebuild.

nginx inserts the result of head() into every page (SSI, see deploy/nginx/templates). When nothing
differs from the built-in text head() returns None and nginx keeps the text that was pre-rendered
into the page, which is also what visitors get if the API is down.
"""
from __future__ import annotations

from html import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SEOMetadata
from app.services import settings_store
from app.services.catalogue import public_catalogue
from app.tools.pages import PAGES
from app.tools.presets import PRESETS
from app.tools.seo_text import category_text
from app.tools.registry import CATEGORIES, TOOLS

ORIGIN = "https://knowledgecrate.in"
Entry = tuple[str, str, bool, str]  # title, description, noindex, canonical path


def full_title(title: str) -> str:
    return title if "KnowledgeCrate" in title else f"{title} | KnowledgeCrate"


# The same titles are built in frontend/scripts/prerender.mjs and pages/ToolPage.tsx, Category.tsx
def _tool(title: str, description: str, path: str, canonical: str | None) -> Entry:
    return full_title(title), description, False, canonical or path


def _category(name: str, description: str, slug: str) -> Entry:
    t = category_text(slug, name, description)
    return full_title(t["title"]), t["seo_description"], False, f"/{slug}"


def _built_in() -> dict[str, Entry]:
    out = {p: (full_title(m["title"]), m["description"], m["noindex"], p) for p, m in PAGES.items()}
    for c in CATEGORIES:
        out[f"/{c['slug']}"] = _category(c["name"], c["description"], c["slug"])
    for t in TOOLS:
        d = t.public()
        out[t.path] = _tool(d["title"], d["description"], t.path, d.get("canonical"))
    for p in PRESETS:
        out[p.path] = _tool(p.title, p.description, p.path, None)
    return out


def _build(db: Session) -> dict:
    built_in = _built_in()
    live = {p: built_in[p] for p in PAGES}
    cat = public_catalogue(db)
    for c in cat["categories"]:
        live[f"/{c['slug']}"] = _category(c["name"], c["description"], c["slug"])
    for t in cat["tools"]:
        live[t["path"]] = _tool(t["title"], t["description"], t["path"], t.get("canonical"))
    for p in cat["presets"]:
        live[p["path"]] = _tool(p["title"], p["description"], p["path"], None)
    for path in built_in.keys() - live.keys():  # hidden by an admin: the page says "not found"
        live[path] = (*built_in["/404"][:2], True, path)
    if not settings_store.get(db, "plans").get("pricing_page_enabled"):
        live["/pricing"] = (*live["/pricing"][:2], True, "/pricing")
    for m in db.execute(select(SEOMetadata)).scalars():
        if m.path in live:
            _, _, noindex, canonical = live[m.path]
            live[m.path] = (full_title(m.title), m.description, noindex or m.noindex, canonical)
    return {
        "heads": {p: _render(e) for p, e in live.items() if e != built_in[p]},
        "sitemap": [p for p, (_, _, noindex, canonical) in live.items() if not noindex and canonical == p],
    }


def _render(e: Entry) -> str:
    title, description, noindex, canonical = e
    t, d, url = escape(title), escape(description), escape(ORIGIN + canonical)
    return (f"<title>{t}</title>\n"
            f'<meta name="description" content="{d}" />\n'
            f'<meta name="robots" content="{"noindex,nofollow" if noindex else "index,follow"}" />\n'
            f'<link rel="canonical" href="{url}" />\n'
            f'<meta property="og:title" content="{t}" />\n'
            f'<meta property="og:description" content="{d}" />\n'
            f'<meta property="og:url" content="{url}" />')


def _data(db: Session) -> dict:
    return settings_store.cached("public:seo", lambda: _build(db))


def head(db: Session, path: str) -> str | None:
    return _data(db)["heads"].get(path)


def sitemap(db: Session) -> str:
    # No <lastmod>: we don't track when a page's text last changed, and a made-up date is worse than none.
    urls = "\n".join(f"  <url><loc>{escape(ORIGIN + p)}</loc></url>" for p in _data(db)["sitemap"])
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{urls}\n</urlset>\n")
