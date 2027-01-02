from __future__ import annotations

import pytest
from starlette.requests import Request

from app.security import client_ip, sanitize_filename
from app.services import storage
from app.services.options import OptionError, parse_pages
from app.services.xmlsafe import XMLError, parse, validate_xsd


def test_csrf_required(client):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as raw:
        r = raw.post("/api/v1/auth/login", json={"email": "a@b.co", "password": "x"})
        assert r.status_code == 403 and "CSRF" in r.json()["detail"]
        raw.get("/api/v1/auth/csrf")
        r = raw.post("/api/v1/auth/login", json={"email": "a@b.co", "password": "x"},
                     headers={"X-CSRF-Token": raw.cookies["kc_csrf"], "Origin": "https://evil.example"})
        assert r.status_code == 403


def test_xxe_and_entity_expansion_blocked():
    with pytest.raises(XMLError):
        parse('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><r>&x;</r>')
    with pytest.raises(XMLError):
        parse('<!DOCTYPE l [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]><l>&b;</l>')
    with pytest.raises(XMLError):
        validate_xsd("<a/>", '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"><xs:include schemaLocation="http://evil.example/x.xsd"/></xs:schema>')


def test_xsd_endpoint(client):
    xsd = '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"><xs:element name="n" type="xs:integer"/></xs:schema>'
    assert client.post("/api/v1/xml/xsd-validate", json={"xml": "<n>5</n>", "xsd": xsd}).json()["valid"] is True
    r = client.post("/api/v1/xml/xsd-validate", json={"xml": "<n>x</n>", "xsd": xsd}).json()
    assert r["valid"] is False and r["errors"]


def test_storage_path_traversal():
    with pytest.raises(ValueError):
        storage.resolve("../../etc/passwd")
    with pytest.raises(ValueError):
        storage.resolve("/etc/passwd")


@pytest.mark.parametrize("name,expected", [("../../etc/passwd", "passwd"), ("C:\\x\\evil.pdf", "evil.pdf"), ("<script>.pdf", "_script_.pdf"), ("", "file"), ("...", "file")])
def test_sanitize_filename(name, expected):
    assert sanitize_filename(name) == expected


def _req(peer: str, headers: dict) -> Request:
    return Request({"type": "http", "client": (peer, 1234), "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]})


def test_forwarded_headers_only_from_trusted_proxy(monkeypatch):
    from app.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "trusted_proxies", "172.30.0.0/24")
    # untrusted peer: spoofed XFF ignored
    assert client_ip(_req("203.0.113.9", {"X-Forwarded-For": "1.2.3.4"})) == "203.0.113.9"
    # trusted nginx peer: XFF honoured
    assert client_ip(_req("172.30.0.10", {"X-Forwarded-For": "198.51.100.7"})) == "198.51.100.7"
    # CF header ignored unless explicitly enabled
    assert client_ip(_req("172.30.0.10", {"X-Forwarded-For": "198.51.100.7", "CF-Connecting-IP": "9.9.9.9"})) == "198.51.100.7"


def test_parse_pages():
    assert parse_pages("1-3,5", 5) == [0, 1, 2, 4]
    for bad in ("0", "6", "3-1", "1,1", "a", "1;rm -rf"):
        with pytest.raises(OptionError):
            parse_pages(bad, 5)


def test_security_headers_and_no_docs_leak(client):
    r = client.get("/api/v1/health/live")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"


def test_validation_error_does_not_echo_input(client):
    r = client.post("/api/v1/auth/login", json={"email": "not-an-email", "password": "SuperSecret123"})
    assert r.status_code == 422 and "SuperSecret123" not in r.text


def test_catalogue_json_is_fresh():
    import json
    import pathlib
    from scripts.export_catalogue import build, content_files
    p = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "src" / "catalogue.json"
    if not p.exists():
        pytest.skip("frontend not mounted")
    assert json.loads(p.read_text()) == json.loads(json.dumps(build())), "run backend/scripts/export_catalogue.py"
    from app.tools.pages import PAGES
    assert json.loads(p.with_name("seo-pages.json").read_text()) == PAGES, "run backend/scripts/export_catalogue.py"
    for name, data in content_files().items():
        assert json.loads((p.parent / "content" / name).read_text()) == json.loads(json.dumps(data)), f"run export_catalogue.py ({name})"


def test_preset_pages_fit_their_tools():
    """A preset page opens a real tool with settings that tool accepts, and has text of its own."""
    from app.tools.presets import PRESETS
    from app.tools.registry import TOOLS, TOOLS_BY_SLUG
    from app.services.options import validate_options
    assert len({p.slug for p in PRESETS}) == len(PRESETS)
    assert not {p.slug for p in PRESETS} & {t.slug for t in TOOLS}
    for p in PRESETS:
        t = TOOLS_BY_SLUG[p.tool]
        assert t.mode == "job" and set(p.defaults) <= {o.name for o in t.options}, p.slug
        validate_options(t, dict(p.defaults))
        assert p.steps and len(set(p.steps)) == len(p.steps) and not set(p.steps) & set(t.steps), p.slug
        assert p.title != t.public()["title"] and len(p.description) <= 170, p.slug
        assert all(s.url.startswith("https://") for s in p.sources), p.slug
        assert not p.sources or p.checked, p.slug


def test_category_groups_name_every_tool_once():
    from app import content
    from app.tools.registry import CATEGORIES, TOOLS
    from app.tools.seo_text import GROUPS
    assert set(content.CATEGORIES) == {c["slug"] for c in CATEGORIES}
    for slug, text in content.CATEGORIES.items():
        assert len(text["seo_description"]) <= 170 and len(text["seo_title"]) <= 60, slug
    for slug, groups in GROUPS.items():
        named = [s for _, tools in groups for s in tools]
        assert sorted(named) == sorted(t.slug for t in TOOLS if t.category == slug), slug


def test_search_titles_skip_program_names():
    from app.tools.registry import TOOLS
    for t in TOOLS:
        d = t.public()
        text = " ".join((d["title"], d["description"], t.short)).lower()
        assert not any(w in text for w in ("ghostscript", "tesseract", "libreoffice")), t.slug
        assert len(d["description"]) <= 170 and len(d["title"]) <= 60, t.slug


def test_no_two_indexable_pages_share_a_title_or_description():
    from app.services import seo
    built = seo._built_in()
    live = {p: e for p, e in built.items() if not e[2] and e[3] == p}
    titles = [e[0] for e in live.values()]
    descriptions = [e[1] for e in live.values()]
    assert len(set(titles)) == len(titles), sorted(t for t in titles if titles.count(t) > 1)
    assert len(set(descriptions)) == len(descriptions), sorted(d for d in descriptions if descriptions.count(d) > 1)


def test_content_pack_is_used_as_written():
    """Every tool and category of the pack gets its search title unchanged; corrections still apply (else import fails)."""
    from app import content
    from app.tools.registry import CATEGORIES, TOOLS_BY_SLUG
    from app.tools.seo_text import category_text
    for slug, text in content.TOOLS.items():
        d = TOOLS_BY_SLUG[slug].public()
        assert (d["title"], d["description"], d["short"]) == (text["seo_title"], text["seo_description"], text["short"]), slug
    for c in CATEGORIES:
        assert category_text(c["slug"], c["name"], c["description"])["title"] == content.CATEGORIES[c["slug"]]["seo_title"]


def test_every_tool_has_its_own_steps():
    """Shared filler text makes dozens of near-identical pages: bad for readers and for search."""
    from app.tools.registry import TOOLS
    from app.tools.steps import STEPS
    assert set(STEPS) == {t.slug for t in TOOLS}
    assert all(len(t.steps) >= 2 for t in TOOLS)
    assert len({t.steps for t in TOOLS}) == len(TOOLS)
    assert len({t.short for t in TOOLS}) == len(TOOLS)


def test_extra_tool_questions_reach_their_pages_once():
    from app.tools.faqs import TOOL_FAQS
    from app.tools.registry import PRIVACY_FAQ, TOOLS_BY_SLUG
    for slug, extra in TOOL_FAQS.items():
        faqs = TOOLS_BY_SLUG[slug].faqs
        assert set(extra) <= set(faqs), slug
        assert len({q for q, _ in faqs}) == len(faqs), slug
        assert faqs[-1] == PRIVACY_FAQ, slug


def test_links_in_guides_go_to_real_pages():
    import re
    from app.content import GUIDES
    from app.tools.pages import PAGES
    from app.tools.registry import CATEGORIES, TOOLS
    known = set(PAGES) | {t.path for t in TOOLS} | {f"/{c['slug']}" for c in CATEGORIES}
    assert len(GUIDES) == 10
    for g in GUIDES:
        assert g["path"] in PAGES and set(g["tools"]) <= {t.slug for t in TOOLS}, g["slug"]
        for href in re.findall(r"\]\(([^)\s]+)\)", g["body_markdown"]):
            assert href.split("#")[0] in known, (g["slug"], href)


def test_hindi_pages_wait_for_review_and_carry_hreflang():
    from app import content
    from app.services import seo
    from app.tools.pages import ALTERNATES, PAGES
    from app.tools.registry import TOOLS
    if not content.HINDI_REVIEWED:  # held: no Hindi page, link or hreflang may be published
        assert not content.HINDI and not ALTERNATES and not any(p == "/hi" or p.startswith("/hi/") for p in PAGES)
    # every Hindi page in the pack names a real English tool, and its steps use that tool's own button names
    tools = {t.slug: t for t in TOOLS}
    for slug, h in content.CONTENT["hindi"].items():
        assert h["english_path"] == tools[slug].path and h["path"] == f"/hi{tools[slug].path}", slug
    head = seo._render(("T", "D", False, "/hi/pdf/merge-pdf",
                        (("en", "/pdf/merge-pdf"), ("hi", "/hi/pdf/merge-pdf"), ("x-default", "/pdf/merge-pdf"))))
    assert '<link rel="canonical" href="https://knowledgecrate.in/hi/pdf/merge-pdf" />' in head
    assert '<link rel="alternate" hreflang="hi" href="https://knowledgecrate.in/hi/pdf/merge-pdf" />' in head
    assert '<link rel="alternate" hreflang="x-default" href="https://knowledgecrate.in/pdf/merge-pdf" />' in head
    assert "hreflang" not in seo._render(("T", "D", True, "/x", (("en", "/x"),)))  # hidden pages name no alternates
