"""Write the tool registry to frontend/src/catalogue.json, page titles to seo-pages.json and longer page text
(tool About and Example, guides, Hindi pages) to frontend/src/content/ (browser + prerender).

Usage: python backend/scripts/export_catalogue.py
A backend test fails if the committed JSON is stale.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from app.content import CONTENT_UPDATED, GUIDES, content_date, GUIDES_INDEX, HINDI, HINDI_INDEX  # noqa: E402
from app.tools.pages import PAGES, lastmod_dates  # noqa: E402
from app.tools.presets import PRESETS  # noqa: E402
from app.tools.seo_text import TOOL_TEXT, category_text  # noqa: E402
from app.tools.registry import CATEGORIES, TOOLS  # noqa: E402


def build() -> dict:
    cats = [c | category_text(c["slug"], c["name"], c["description"]) for c in CATEGORIES]
    return {"categories": cats, "tools": [t.public() | {"popular": t.popular} for t in TOOLS],
            "presets": [p.public() for p in PRESETS]}


def content_files() -> dict[str, object]:
    """Text only the pages that show it need, kept out of the catalogue every page loads."""
    tool_text: dict[str, dict] = {t.slug: {k: TOOL_TEXT[t.slug][k] for k in ("about", "example") if TOOL_TEXT.get(t.slug, {}).get(k)}
                                  for t in TOOLS}
    for g in GUIDES:  # each tool page links back to the guides that use it
        for slug in g["tools"]:
            tool_text[slug].setdefault("guides", []).append({"path": g["path"], "title": g["h1"]})
    guides = {"index": GUIDES_INDEX,
              "guides": [{k: g[k] for k in ("slug", "path", "h1", "seo_title", "seo_description", "tools", "body_markdown")}
                         | {"published": g.get("published") or CONTENT_UPDATED,
                            "updated": content_date(g) if content_date(g) != (g.get("published") or CONTENT_UPDATED) else None}
                         for g in GUIDES]}
    guide_list = [{"path": g["path"], "title": g["h1"]} for g in GUIDES]  # small list for the homepage
    # Hindi pages: empty until the text has been checked (app/content HINDI_REVIEWED)
    hindi = {"index": HINDI_INDEX if HINDI else None,
             "pages": {s: {k: h[k] for k in ("path", "english_path", "name", "seo_title", "seo_description", "short", "about", "steps", "faqs")}
                       for s, h in HINDI.items()}}
    return {"tool-text.json": tool_text, "guides.json": guides, "guides-list.json": guide_list, "hindi.json": hindi,
            "lastmod.json": lastmod_dates()}


if __name__ == "__main__":
    src = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "src"
    out = src / "catalogue.json"
    (src / "seo-pages.json").write_text(json.dumps(PAGES, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    out.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (src / "content").mkdir(exist_ok=True)
    for name, data in content_files().items():
        (src / "content" / name).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(TOOLS)} tools, {len(PRESETS)} preset pages)")
