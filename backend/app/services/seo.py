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
from app.tools.pages import ALTERNATES, PAGES, lastmod_dates
from app.tools.presets import PRESETS
from app.tools.seo_text import category_text
from app.tools.registry import CATEGORIES, TOOLS

ORIGIN = "https://knowledgecrate.in"
Entry = tuple[str, str, bool, str, tuple]  # title, description, noindex, canonical path, hreflang alternates


def full_title(title: str) -> str:
    return title if "KnowledgeCrate" in title else f"{title} | KnowledgeCrate"


# Tool, preset and category titles arrive final (tools/seo_text.py); pages marked "exact" too. The same
# titles are used by frontend/scripts/prerender.mjs, lib/seo.ts, pages/ToolPage.tsx and Category.tsx.
def _tool(title: str, description: str, path: str, canonical: str | None) -> Entry:
    return title, description, False, canonical or path, ALTERNATES.get(path, ())


def _category(name: str, description: str, slug: str) -> Entry:
    t = category_text(slug, name, description)
    return t["title"], t["seo_description"], False, f"/{slug}", ()


def _page(m: dict) -> str:
    return m["title"] if m.get("exact") else full_title(m["title"])


def _built_in() -> dict[str, Entry]:
    out = {p: (_page(m), m["description"], m["noindex"], p, ALTERNATES.get(p, ())) for p, m in PAGES.items()}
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
        live[path] = (*built_in["/404"][:2], True, path, ())
    for p, m in PAGES.items():  # a Hindi page whose English tool is hidden is hidden too
        if m.get("english") and live[m["english"]][2]:
            live[p] = (*built_in["/404"][:2], True, p, ())
    if not settings_store.get(db, "plans").get("pricing_page_enabled"):
        live["/pricing"] = (*live["/pricing"][:2], True, "/pricing", ())
    for m in db.execute(select(SEOMetadata)).scalars():
        if m.path in live:
            _, _, noindex, canonical, alts = live[m.path]
            live[m.path] = (full_title(m.title), m.description, noindex or m.noindex, canonical, alts)
    return {
        "heads": {p: _render(e) for p, e in live.items() if e != built_in[p]},
        "sitemap": [p for p, (_, _, noindex, canonical, _) in live.items() if not noindex and canonical == p],
    }


def _render(e: Entry) -> str:
    title, description, noindex, canonical, alts = e
    t, d, url = escape(title), escape(description), escape(ORIGIN + canonical)
    alt = "".join(f'<link rel="alternate" hreflang="{h}" href="{escape(ORIGIN + p)}" />\n' for h, p in alts if not noindex)
    return (f"<title>{t}</title>\n"
            f'<meta name="description" content="{d}" />\n'
            f'<meta name="robots" content="{"noindex,nofollow" if noindex else "index,follow"}" />\n'
            f'<link rel="canonical" href="{url}" />\n'
            f"{alt}"
            f'<meta property="og:title" content="{t}" />\n'
            f'<meta property="og:description" content="{d}" />\n'
            f'<meta property="og:url" content="{url}" />')


def _data(db: Session) -> dict:
    return settings_store.cached("public:seo", lambda: _build(db))


def head(db: Session, path: str) -> str | None:
    return _data(db)["heads"].get(path)


def sitemap(db: Session) -> str:
    # <lastmod> only where app/content records when the page's text changed; a made-up date is worse than none.
    dates = lastmod_dates()
    urls = "\n".join(f"  <url><loc>{escape(ORIGIN + p)}</loc>" + (f"<lastmod>{dates[p]}</lastmod>" if p in dates else "") + "</url>"
                     for p in _data(db)["sitemap"])
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{urls}\n</urlset>\n")
