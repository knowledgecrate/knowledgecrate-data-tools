from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Tool, ToolCategory
from app.tools.registry import CATEGORIES, TOOLS, TOOLS_BY_SLUG
from app.tools.seo_text import category_text, fallback_title


def sync_registry(db: Session) -> None:
    """Insert registry tools/categories missing from the DB. Never overwrites admin edits."""
    existing_c = {c.slug for c in db.execute(select(ToolCategory)).scalars()}
    for i, c in enumerate(CATEGORIES):
        if c["slug"] not in existing_c:
            db.add(ToolCategory(slug=c["slug"], name=c["name"], description=c["description"], sort_order=i * 10))
    db.flush()
    existing_t = {t.slug for t in db.execute(select(Tool)).scalars()}
    for i, t in enumerate(TOOLS):
        if t.slug not in existing_t:
            db.add(Tool(slug=t.slug, category_slug=t.category, name=t.name, short_description=t.short,
                        popular=t.popular, sort_order=i * 10))
    db.commit()


def public_catalogue(db: Session, include_hidden: bool = False) -> dict:
    cats = db.execute(select(ToolCategory).order_by(ToolCategory.sort_order)).scalars().all()
    rows = db.execute(select(Tool).order_by(Tool.sort_order)).scalars().all()
    tools = []
    for r in rows:
        d = TOOLS_BY_SLUG.get(r.slug)
        if d is None:  # in DB but not implemented in code: never shown
            continue
        if not include_hidden and not r.visible:
            continue
        item = d.public()
        item.update(name=r.name, short=r.short_description, popular=r.popular, visible=r.visible,
                    sort_order=r.sort_order, added_at=r.added_at.isoformat())
        # An admin's rename or new short line wins over the written search title or description
        if r.name != d.name:
            item["title"] = fallback_title(r.name)
        if r.short_description != d.short:
            item["description"] = r.short_description
        tools.append(item)
    visible_cats = [
        {"slug": c.slug, "name": c.name, "description": c.description, "visible": c.visible}
        | category_text(c.slug, c.name, c.description)
        for c in cats if include_hidden or c.visible
    ]
    cat_slugs = {c["slug"] for c in visible_cats}
    shown = [t for t in tools if t["category"] in cat_slugs]
    from app.tools.presets import PRESETS  # a preset page exists while its tool is shown

    slugs = {t["slug"] for t in shown}
    return {"categories": visible_cats, "tools": shown, "presets": [p.public() for p in PRESETS if p.tool in slugs]}


def visible_tool(db: Session, slug: str):
    d = TOOLS_BY_SLUG.get(slug)
    if not d:
        return None
    row = db.get(Tool, slug)
    if row and not row.visible:
        return None
    cat = db.get(ToolCategory, d.category)
    if cat and not cat.visible:
        return None
    return d
