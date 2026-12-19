"""Write the tool registry to frontend/src/catalogue.json and page titles to seo-pages.json (browser + prerender).

Usage: python backend/scripts/export_catalogue.py
A backend test fails if the committed JSON is stale.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from app.tools.pages import PAGES  # noqa: E402
from app.tools.registry import CATEGORIES, TOOLS  # noqa: E402


def build() -> dict:
    return {"categories": CATEGORIES, "tools": [t.public() | {"popular": t.popular} for t in TOOLS]}


if __name__ == "__main__":
    src = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "src"
    out = src / "catalogue.json"
    (src / "seo-pages.json").write_text(json.dumps(PAGES, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    out.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(TOOLS)} tools)")
