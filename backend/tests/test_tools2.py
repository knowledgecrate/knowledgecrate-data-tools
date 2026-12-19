"""PDF resize, icons and favicons, HEIC/AVIF/SVG/ICO images to PDF, HTML and web page to PDF (with the
SSRF guard), and the currency rates service."""
from __future__ import annotations

import io
import ipaddress
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import fitz
import pytest
from PIL import Image

from app.services import fx, webfetch
from app.services.validation import ValidationFailed, check_svg, sniff
from app.worker.processors import PROCESSORS, In, Result
from app.worker.sandbox import ToolError
from tests.helpers import make_pdf, make_png
from tests.test_admin import login, make_user

PDF = "application/pdf"
PT = 72 / 25.4


@pytest.fixture
def work(tmp_path):
    d = tmp_path / "work"
    d.mkdir()
    return d


def f(tmp_path: Path, name: str, data: bytes, mime: str) -> In:
    p = tmp_path / name
    p.write_bytes(data)
    return In(p, name, mime)


def _a3_landscape_and_letter() -> bytes:
    doc = fitz.open()
    doc.new_page(width=420 * PT, height=297 * PT).insert_text((72, 72), "Wide page")
    p = doc.new_page(width=612, height=792)
    p.insert_text((72, 72), "Rotated page")
    p.set_rotation(90)
    return doc.tobytes()


# ------------------------------------------------------------------ PDF resize
def test_resize_fit_keeps_orientation_and_centres(tmp_path, work):
    res = PROCESSORS["pdf_resize"]([f(tmp_path, "in.pdf", _a3_landscape_and_letter(), PDF)],
                                   {"size": "a4", "mode": "fit", "orientation": "auto", "margin_mm": 0}, work)
    assert isinstance(res, Result) and res[0].name == "in-a4.pdf" and "now A4" in res.note
    doc = fitz.open(res[0].path)
    w0, h0 = doc[0].rect.width, doc[0].rect.height
    assert abs(w0 - 297 * PT) < 1 and abs(h0 - 210 * PT) < 1  # landscape stays landscape
    w1, h1 = doc[1].rect.width, doc[1].rect.height  # rotated Letter is displayed landscape
    assert w1 > h1 and "Wide page" in doc[0].get_text() and "Rotated page" in doc[1].get_text()


def test_resize_actual_size_reports_cropping_and_custom_portrait(tmp_path, work):
    src = f(tmp_path, "big.pdf", _a3_landscape_and_letter(), PDF)
    res = PROCESSORS["pdf_resize"]([src], {"size": "a5", "mode": "actual", "orientation": "portrait", "margin_mm": 5}, work)
    assert "cropped" in res.note
    assert all(p.rect.width < p.rect.height for p in fitz.open(res[0].path))
    w2 = tmp_path / "w2"; w2.mkdir()
    res = PROCESSORS["pdf_resize"]([f(tmp_path, "s.pdf", make_pdf(1), PDF)],
                                   {"size": "custom", "width_mm": 100, "height_mm": 150, "mode": "shrink", "margin_mm": 0}, w2)
    p = fitz.open(res[0].path)[0]
    assert abs(p.rect.width - 100 * PT) < 1 and abs(p.rect.height - 150 * PT) < 1 and "cropped" not in res.note
    with pytest.raises(ToolError):
        PROCESSORS["pdf_resize"]([src], {"size": "custom", "width_mm": 5, "height_mm": 5}, w2)


# ------------------------------------------------------------------ images
SVG_OK = (b'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">'
          b'<rect width="200" height="100" fill="#1e90ff"/><text x="20" y="60" font-size="30">Vector</text></svg>')


def _img(fmt: str, **kw) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (120, 80), (40, 160, 90)).save(b, fmt, **kw)
    return b.getvalue()


def test_sniff_new_image_types(tmp_path):
    from app.services.validation import register_image_formats

    register_image_formats()
    for name, data, mime in (("p.heic", _img("HEIF"), "image/heic"), ("p.avif", _img("AVIF"), "image/avif"),
                             ("i.ico", _img("ICO"), "image/x-icon"), ("v.svg", SVG_OK, "image/svg+xml"),
                             ("p.html", b"<!doctype html><html><body>x</body></html>", "text/html")):
        p = tmp_path / name
        p.write_bytes(data)
        assert sniff(p, Path(name).suffix) == mime, name


def test_images_to_pdf_heic_avif_ico_svg(tmp_path, work):
    from app.services.validation import register_image_formats

    register_image_formats()
    ins = [f(tmp_path, "a.heic", _img("HEIF"), "image/heic"), f(tmp_path, "b.avif", _img("AVIF"), "image/avif"),
           f(tmp_path, "c.ico", _img("ICO"), "image/x-icon"), f(tmp_path, "d.svg", SVG_OK, "image/svg+xml")]
    out = PROCESSORS["images_to_pdf"](ins, {}, work)
    doc = fitz.open(out[0].path)
    assert len(doc) == 4
    assert "Vector" in doc[3].get_text()  # SVG kept as vector text, not a bitmap


@pytest.mark.parametrize("svg", [
    b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
    b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:x="http://www.w3.org/1999/xlink"><image x:href="file:///etc/passwd"/></svg>',
    b'<svg xmlns="http://www.w3.org/2000/svg"><image href="http://169.254.169.254/latest"/></svg>',
    b'<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]><svg xmlns="http://www.w3.org/2000/svg">&x;</svg>',
    b'<svg xmlns="http://www.w3.org/2000/svg"><style>@import url(http://evil.example/a.css);</style></svg>',
    b'<svg xmlns="http://www.w3.org/2000/svg"><rect style="fill:url(http://evil.example/x)"/></svg>',
    b'<svg xmlns="http://www.w3.org/2000/svg"><foreignObject><p>x</p></foreignObject></svg>',
    b'<html/>',
])
def test_svg_with_scripts_or_external_references_rejected(svg):
    with pytest.raises(ValidationFailed):
        check_svg(svg)


def test_svg_internal_references_allowed():
    check_svg(b'<svg xmlns="http://www.w3.org/2000/svg"><defs><linearGradient id="g"/></defs>'
              b'<rect style="fill:url(#g)" width="5" height="5"/><use href="#g"/></svg>')


def test_ico_generator_sizes(tmp_path, work):
    out = PROCESSORS["ico_generate"]([f(tmp_path, "logo.png", make_png(300, 120), "image/png")], {"sizes": "small", "fit": "contain"}, work)
    assert out[0].name == "logo.ico"
    im = Image.open(out[0].path)
    assert set(im.info["sizes"]) == {(16, 16), (32, 32), (48, 48)}
    w2 = tmp_path / "w2"; w2.mkdir()
    out = PROCESSORS["ico_generate"]([f(tmp_path, "v.svg", SVG_OK, "image/svg+xml")], {"sizes": "all", "fit": "cover"}, w2)
    assert (256, 256) in Image.open(out[0].path).info["sizes"]


def test_favicon_package(tmp_path, work):
    out = PROCESSORS["favicon_generate"]([f(tmp_path, "logo.png", make_png(64, 64), "image/png")],
                                         {"fit": "contain", "background": "#112233", "app_name": 'My <b>"App"'}, work)
    z = zipfile.ZipFile(out[0].path)
    assert set(z.namelist()) == {"favicon.ico", "favicon-16x16.png", "favicon-32x32.png", "android-chrome-192x192.png",
                                 "android-chrome-512x512.png", "apple-touch-icon.png", "site.webmanifest", "head-tags.html"}
    assert Image.open(io.BytesIO(z.read("apple-touch-icon.png"))).size == (180, 180)
    m = json.loads(z.read("site.webmanifest"))
    assert m["name"] == "My bApp"
    assert m["theme_color"] == "#112233"
    with pytest.raises(ToolError):
        PROCESSORS["favicon_generate"]([f(tmp_path, "l2.png", make_png(), "image/png")], {"background": "red"}, tmp_path)


# ------------------------------------------------------------------ HTML to PDF
def test_html_to_pdf_renders_offline_and_blocks_external_resources(tmp_path, work):
    png = make_png(10, 10)
    import base64

    html = (b"<!doctype html><html><head><title>Invoice 42</title>"
            b'<link rel="stylesheet" href="http://169.254.169.254/latest/meta-data">'
            b"<style>h1{color:#c00}</style></head><body><h1>Invoice 42</h1>"
            b'<img src="data:image/png;base64,' + base64.b64encode(png) + b'">'
            b'<img src="file:///etc/passwd"><iframe src="http://10.0.0.1/"></iframe>'
            b"<script>document.write('SCRIPT RAN')</script><p>Total: 100</p></body></html>")
    out = PROCESSORS["html_to_pdf"]([f(tmp_path, "invoice.html", html, "text/html")],
                                    {"page_size": "a4", "orientation": "portrait", "margin_mm": 15}, work)
    assert out[0].name == "invoice.pdf"
    doc = fitz.open(out[0].path)
    text = doc[0].get_text()
    assert "Invoice 42" in text and "Total: 100" in text and "SCRIPT RAN" not in text and "root:" not in text
    assert doc[0].get_images()  # the data: image was embedded
    assert abs(doc[0].rect.width - 210 * PT) < 1


def test_html_child_fetcher_serves_only_the_bundle(tmp_path):
    from app.worker.html_child import make_fetcher

    (tmp_path / "res").mkdir()
    (tmp_path / "res" / "0").write_bytes(b"body{}")
    fetch = make_fetcher(tmp_path, {"https://site.example/a.css": {"file": "res/0", "type": "text/css"}})
    fetch.fetch("https://site.example/a.css")  # listed in the manifest: served
    for url in ("file:///etc/passwd", "http://127.0.0.1/", "https://site.example/other.css"):
        with pytest.raises(Exception):
            fetch.fetch(url)


# ------------------------------------------------------------------ web page fetch (SSRF guard)
def test_is_public():
    ok = lambda s: webfetch.is_public(ipaddress.ip_address(s))  # noqa: E731
    assert ok("1.1.1.1") and ok("2606:4700:4700::1111")
    for bad in ("127.0.0.1", "10.1.2.3", "172.18.0.5", "192.168.1.10", "169.254.169.254", "100.64.0.1", "0.0.0.0",
                "224.0.0.1", "::1", "fe80::1", "fc00::1", "::ffff:10.0.0.1", "::ffff:127.0.0.1", "240.0.0.1"):
        assert not ok(bad), bad


@pytest.mark.parametrize("url,msg", [
    ("ftp://example.com/", "http"), ("file:///etc/passwd", "http"), ("https://user:pw@example.com/", "user name"),
    ("https://example.com:8443/", "ports"), ("http://localhost/", "private"), ("http://127.0.0.1/", "private"),
    ("http://[::1]/", "private"), ("http://postgres/", ""), ("http://169.254.169.254/latest", "private"),
])
def test_fetch_refuses_unsafe_urls(url, msg):
    with pytest.raises(webfetch.FetchError) as e:
        webfetch.fetch_bundle(url)
    assert msg in str(e.value)


class _Site(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):  # noqa: N802
        port = self.server.server_address[1]
        routes = {
            "/": (200, "text/html; charset=utf-8",
                  b'<html><head><title>Hello page</title><link rel="stylesheet" href="/s.css"></head>'
                  b'<body style="background:url(/bg.png)"><h1>Hello from the web</h1><img src="img.png"><img src="/missing.png"></body></html>'),
            "/s.css": (200, "text/css", b'@import "/more.css"; h1 { color: red; background: url(dot.png) }'),
            "/more.css": (200, "text/css", b"p { margin: 0 }"),
            "/img.png": (200, "image/png", make_png(8, 8)), "/dot.png": (200, "image/png", make_png(2, 2)),
            "/bg.png": (200, "image/png", make_png(4, 4)),
            "/file.zip": (200, "application/zip", b"PK\x03\x04"),
        }
        if self.path == "/go-private":
            self.send_response(302); self.send_header("Location", f"http://127.0.0.2:{port}/"); self.end_headers(); return
        if self.path == "/loop":
            self.send_response(302); self.send_header("Location", "/loop"); self.end_headers(); return
        code, ctype, body = routes.get(self.path, (404, "text/plain", b"no"))
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)


@pytest.fixture
def site(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(webfetch, "ALLOWED_PORTS", frozenset({80, 443, srv.server_address[1]}))
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


only_127_0_0_1 = lambda ip: str(ip) == "127.0.0.1"  # noqa: E731 - stands in for "public" in tests


def test_fetch_bundle_and_render_web_page(site, tmp_path, work):
    data, info = webfetch.fetch_bundle(site + "/", allow=only_127_0_0_1)
    z = zipfile.ZipFile(io.BytesIO(data))
    man = json.loads(z.read("manifest.json"))
    got = set(man["resources"])
    assert {site + "/s.css", site + "/more.css", site + "/dot.png", site + "/img.png", site + "/bg.png"} <= got
    assert site + "/missing.png" not in got and info["skipped"] >= 1
    assert info["title"] == "Hello page" and man["encoding"] == "utf-8"  # from the Content-Type header
    out = PROCESSORS["web_to_pdf"]([f(tmp_path, "b.zip", data, "application/zip")],
                                   {"page_size": "a4", "orientation": "portrait", "margin_mm": 12}, work)
    assert out[0].name == "Hello page.pdf"
    doc = fitz.open(out[0].path)
    assert "Hello from the web" in doc[0].get_text() and doc[0].get_images()


def test_fetch_blocks_redirect_to_private_address_and_non_pages(site):
    with pytest.raises(webfetch.FetchError, match="private"):
        webfetch.fetch_bundle(site + "/go-private", allow=only_127_0_0_1)
    with pytest.raises(webfetch.FetchError, match="redirected too many"):
        webfetch.fetch_bundle(site + "/loop", allow=only_127_0_0_1)
    with pytest.raises(webfetch.FetchError, match="not a web page"):
        webfetch.fetch_bundle(site + "/file.zip", allow=only_127_0_0_1)
    with pytest.raises(webfetch.FetchError, match="404"):
        webfetch.fetch_bundle(site + "/nothing", allow=only_127_0_0_1)


def test_url_jobs_need_verified_account_and_never_store_the_url(client, db, monkeypatch, site):
    from app.models import Job

    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    body = {"tool": "weblink-to-pdf", "url": site + "/", "options": {"page_size": "a4"}}
    assert client.post("/api/v1/jobs/url", json=body).status_code == 401
    # the upload endpoint does not take URL tools
    r = client.post("/api/v1/jobs", data={"tool": "weblink-to-pdf", "options": "{}"},
                    files=[("files", ("a.zip", b"PK\x05\x06" + b"\0" * 18, "application/zip"))])
    assert r.status_code == 404
    make_user(db, "web@example.com")
    login(client, "web@example.com")
    assert client.post("/api/v1/jobs/url", json={**body, "url": "http://10.0.0.1/"}).status_code == 400
    real = webfetch.fetch_bundle
    monkeypatch.setattr(webfetch, "fetch_bundle", lambda url: real(url, allow=only_127_0_0_1))
    r = client.post("/api/v1/jobs/url", json=body)
    assert r.status_code == 201, r.text
    job = db.get(Job, __import__("uuid").UUID(r.json()["job"]["id"]))
    assert job.state.value == "QUEUED" and site not in json.dumps(job.options) and "url" not in job.options
    assert client.post("/api/v1/jobs/url", json={**body, "tool": "merge-pdf"}).status_code == 404


# ------------------------------------------------------------------ currency rates
ECB = b"""<?xml version="1.0" encoding="UTF-8"?>
<gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01" xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">
<gesmes:subject>Reference rates</gesmes:subject><Cube><Cube time="2026-12-15">
<Cube currency="USD" rate="1.0812"/><Cube currency="JPY" rate="162.10"/><Cube currency="GBP" rate="0.8301"/>
<Cube currency="INR" rate="92.415"/><Cube currency="CHF" rate="0.9402"/><Cube currency="AUD" rate="1.6420"/>
<Cube currency="CAD" rate="1.4870"/><Cube currency="CNY" rate="7.8120"/><Cube currency="SGD" rate="1.4560"/>
<Cube currency="SEK" rate="11.420"/><Cube currency="bad" rate="x"/></Cube></Cube></gesmes:Envelope>"""


def test_fx_parse_and_endpoint(client, db, monkeypatch):
    d = fx.parse(ECB)
    assert d["date"] == "2026-12-15" and d["rates"]["INR"] == 92.415 and d["rates"]["EUR"] == 1.0 and "BAD" not in d["rates"]
    with pytest.raises(fx.FxError):
        fx.parse(b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>')
    fx._last_attempt = None
    monkeypatch.setattr(fx, "fetch", lambda: (_ for _ in ()).throw(OSError("offline")))
    assert client.get("/api/v1/fx").status_code == 503
    fx._last_attempt = None
    assert fx.refresh_if_stale(db, force=True, fetcher=lambda: fx.parse(ECB)) is True
    assert fx.refresh_if_stale(db, fetcher=lambda: pytest.fail("should not refetch")) is False
    r = client.get("/api/v1/fx")
    assert r.status_code == 200 and r.json()["rates"]["USD"] == 1.0812 and r.json()["date"] == "2026-12-15"
