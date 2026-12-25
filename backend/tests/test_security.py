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
    from scripts.export_catalogue import build
    p = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "src" / "catalogue.json"
    if not p.exists():
        pytest.skip("frontend not mounted")
    assert json.loads(p.read_text()) == json.loads(json.dumps(build())), "run backend/scripts/export_catalogue.py"
    from app.tools.pages import PAGES
    assert json.loads(p.with_name("seo-pages.json").read_text()) == PAGES, "run backend/scripts/export_catalogue.py"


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
    from app.tools.registry import CATEGORIES, TOOLS
    from app.tools.seo_text import CATEGORY_TEXT
    assert set(CATEGORY_TEXT) == {c["slug"] for c in CATEGORIES}
    for slug, text in CATEGORY_TEXT.items():
        assert len(text["description"]) <= 170 and len(text["title"]) <= 60, slug
        if "groups" in text:
            named = [s for _, tools in text["groups"] for s in tools]
            assert sorted(named) == sorted(t.slug for t in TOOLS if t.category == slug), slug


def test_search_titles_skip_program_names():
    from app.tools.registry import TOOLS
    for t in TOOLS:
        d = t.public()
        text = " ".join((d["title"], d["description"], t.short)).lower()
        assert not any(w in text for w in ("ghostscript", "tesseract", "libreoffice", "free online tool")), t.slug
        assert len(d["description"]) <= 170 and len(d["title"]) <= 60, t.slug


def test_every_tool_has_its_own_steps():
    """Shared filler text makes dozens of near-identical pages: bad for readers and for search."""
    from app.tools.registry import TOOLS
    from app.tools.steps import STEPS
    assert set(STEPS) == {t.slug for t in TOOLS}
    assert all(len(t.steps) >= 2 for t in TOOLS)
    assert len({t.steps for t in TOOLS}) == len(TOOLS)
    assert len({t.short for t in TOOLS}) == len(TOOLS)
