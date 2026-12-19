"""Fetch a public web page and its stylesheets, images and fonts for Web page to PDF.

Runs in the API (the worker has no internet access). Server-side request forgery is the risk,
so every request:
  * must be http(s) on port 80/443, with no user:password@ in the URL;
  * resolves the host and requires EVERY address to be public (no private, loopback, link-local,
    carrier-grade NAT, multicast or reserved ranges, IPv4 or IPv6), which also rules out the Docker
    service names (postgres, redis, worker), the LAN and the host machine;
  * connects to that vetted address (pinned), so a DNS answer can't change between check and use;
    TLS still verifies the certificate for the real host name;
  * follows at most 5 redirects, each checked the same way;
  * has byte, count and time limits; responses are not decompressed (Accept-Encoding: identity).
The bundle is handed to the worker, which renders it offline (worker/html_child.py).
"""
from __future__ import annotations

import http.client
import io
import ipaddress
import json
import re
import socket
import ssl
import time
import zipfile
from collections.abc import Callable
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

MAX_PAGE = 5 * 1024 * 1024
MAX_RESOURCE = 4 * 1024 * 1024
MAX_TOTAL = 15 * 1024 * 1024
MAX_RESOURCES = 60
TOTAL_SECONDS = 30
REQUEST_TIMEOUT = 10
MAX_REDIRECTS = 5
ALLOWED_PORTS = frozenset({80, 443})  # tests widen this for a local server
USER_AGENT = "Mozilla/5.0 (compatible; KnowledgeCrate-PDF/1.0; +https://knowledgecrate.in/convert/weblink-to-pdf)"


class FetchError(Exception):
    """User-facing reason (safe to show)."""


def is_public(ip: ipaddress._BaseAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast and not ip.is_reserved and not ip.is_unspecified


def resolve(host: str, port: int, allow: Callable[[ipaddress._BaseAddress], bool] = is_public) -> str:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise FetchError("That web address could not be found.") from None
    ips = []
    for info in infos:
        try:
            ips.append(ipaddress.ip_address(info[4][0].split("%", 1)[0]))
        except ValueError:
            continue
    if not ips:
        raise FetchError("That web address could not be found.")
    if not all(allow(ip) for ip in ips):
        raise FetchError("That address is on a private or local network, which is not allowed.")
    return str(ips[0])


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, ip: str, host: str, port: int, timeout: float):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip

    def connect(self):
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, ip: str, host: str, port: int, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self._ip = ip

    def connect(self):
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


def check_url(url: str) -> tuple[str, str, int]:
    try:
        u = urlsplit(url.strip())
        port = u.port
    except ValueError:
        raise FetchError("That is not a valid web address.") from None
    if u.scheme not in ("http", "https") or not u.hostname:
        raise FetchError("Enter a full web address starting with http:// or https://.")
    if u.username or u.password:
        raise FetchError("Web addresses with a user name or password are not allowed.")
    port = port or (443 if u.scheme == "https" else 80)
    if port not in ALLOWED_PORTS:
        raise FetchError("Only the standard web ports (80 and 443) are allowed.")
    return u.scheme, u.hostname, port


def get(url: str, accept: str, limit: int, deadline: float,
        allow: Callable[[ipaddress._BaseAddress], bool] = is_public) -> tuple[str, str, bytes]:
    """GET with redirects; returns (final_url, content_type header (lower case), body)."""
    for _ in range(MAX_REDIRECTS + 1):
        scheme, host, port = check_url(url)
        left = deadline - time.monotonic()
        if left <= 0:
            raise FetchError("The website took too long to respond.")
        ip = resolve(host, port, allow)
        cls = _PinnedHTTPS if scheme == "https" else _PinnedHTTP
        conn = cls(ip, host, port, timeout=min(REQUEST_TIMEOUT, left))
        u = urlsplit(url)
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        try:
            conn.request("GET", path, headers={"Host": u.netloc.rsplit("@", 1)[-1], "User-Agent": USER_AGENT,
                                               "Accept": accept, "Accept-Encoding": "identity", "Connection": "close"})
            resp = conn.getresponse()
            if resp.status in (301, 302, 303, 307, 308) and resp.getheader("Location"):
                url = urljoin(url, resp.getheader("Location"))
                continue
            if resp.status >= 400:
                raise FetchError(f"The website answered with an error ({resp.status}).")
            ctype = (resp.getheader("Content-Type") or "").strip().lower()[:200]
            body = resp.read(limit + 1)
            if len(body) > limit:
                raise FetchError("The page or one of its files is too large.")
            return url, ctype, body
        except (OSError, http.client.HTTPException, ssl.SSLError) as e:
            if isinstance(e, ssl.SSLCertVerificationError):
                raise FetchError("The website's security certificate is not valid.") from None
            raise FetchError("The website could not be reached.") from None
        finally:
            conn.close()
    raise FetchError("The website redirected too many times.")


class _Refs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.base: str | None = None
        self.css: list[str] = []
        self.images: list[str] = []
        self.inline_css: list[str] = []
        self.title = ""
        self._in_style = self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "base" and a.get("href") and self.base is None:
            self.base = a["href"]
        elif tag == "link" and "stylesheet" in a.get("rel", "").lower().split() and a.get("href"):
            self.css.append(a["href"])
        elif tag in ("img", "input") and a.get("src"):
            self.images.append(a["src"])
        elif tag == "style":
            self._in_style = True
        elif tag == "title":
            self._in_title = True
        if "style" in a:
            self.inline_css.append(a["style"])

    def handle_endtag(self, tag):
        self._in_style = self._in_style and tag != "style"
        self._in_title = self._in_title and tag != "title"

    def handle_data(self, data):
        if self._in_style:
            self.inline_css.append(data)
        elif self._in_title and len(self.title) < 200:
            self.title += data


_CSS_URL = re.compile(r"""url\(\s*['"]?([^'")\s]+)['"]?\s*\)|@import\s+['"]([^'"]+)['"]""", re.I)


def _css_refs(css: str) -> tuple[list[str], list[str]]:
    """(imported stylesheets, other urls such as images and fonts)."""
    imports, urls = [], []
    for m in _CSS_URL.finditer(css):
        if m.group(2):
            imports.append(m.group(2))
        elif not m.group(1).startswith(("data:", "#")):
            urls.append(m.group(1))
    return imports, urls


def _charset(body: bytes) -> str | None:
    m = re.search(rb"""<meta[^>]+charset=["']?([\w-]{2,40})""", body[:4096], re.I)
    return m.group(1).decode() if m else None


def fetch_bundle(url: str, allow: Callable[[ipaddress._BaseAddress], bool] = is_public) -> tuple[bytes, dict]:
    """Returns (zip bytes, info). The ZIP holds index.html, manifest.json and res/N."""
    deadline = time.monotonic() + TOTAL_SECONDS
    final, header, html = get(url, "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1", MAX_PAGE, deadline, allow)
    ctype = header.split(";")[0].strip()
    if ctype and ctype not in ("text/html", "application/xhtml+xml"):
        raise FetchError("That link is not a web page (it may be a file download).")
    m = re.search(r"charset=[\"']?([\w-]{2,40})", header)
    encoding = m.group(1) if m else _charset(html)
    try:
        "".encode(encoding or "utf-8")
    except LookupError:
        encoding = None
    text = html.decode(encoding or "utf-8", errors="replace")
    refs = _Refs()
    try:
        refs.feed(text)
    except Exception:  # noqa: BLE001
        pass
    base = urljoin(final, refs.base) if refs.base else final
    resources: dict[str, dict] = {}
    files: list[tuple[str, bytes]] = []
    total = len(html)
    skipped = 0

    def take(ref: str, kind: str, origin: str) -> bytes | None:
        nonlocal total, skipped
        absu = urljoin(origin, ref.strip()).split("#", 1)[0]
        if not absu.startswith(("http://", "https://")) or absu in resources:
            return None
        if len(resources) >= MAX_RESOURCES or time.monotonic() > deadline - 2:
            skipped += 1
            return None
        try:
            _, rheader, body = get(absu, "text/css,*/*;q=0.1" if kind == "css" else "image/*,font/*,*/*;q=0.5",
                                 min(MAX_RESOURCE, MAX_TOTAL - total), deadline, allow)
        except FetchError:
            skipped += 1
            return None
        rtype = rheader.split(";")[0].strip()
        if kind == "css" and rtype not in ("text/css", "", "text/plain"):
            skipped += 1
            return None
        name = f"res/{len(files)}"
        files.append((name, body))
        resources[absu] = {"file": name, "type": rtype or ("text/css" if kind == "css" else "")}
        total += len(body)
        return body

    # Order matters when the file cap is reached: stylesheets (layout), then the page's own images
    # (content), then what stylesheets reference (fonts, icons, backgrounds).
    sheets = [(ref, base) for ref in refs.css]
    css_assets: list[tuple[str, str]] = []
    i = 0
    while i < len(sheets) and i < 20:  # stylesheets, and their @imports (bounded)
        ref, origin = sheets[i]
        body = take(ref, "css", origin)
        i += 1
        if body is None:
            continue
        sheet_url = urljoin(origin, ref).split("#", 1)[0]
        imports, urls = _css_refs(body.decode("utf-8", errors="replace"))
        sheets += [(x, sheet_url) for x in imports]
        css_assets += [(x, sheet_url) for x in urls]
    for ref in refs.images:
        if not ref.startswith("data:"):
            take(ref, "asset", base)
    for css in refs.inline_css:
        css_assets += [(x, base) for x in _css_refs(css)[1]]
    for ref, origin in css_assets:
        take(ref, "asset", origin)

    host = urlsplit(final).hostname or "page"
    manifest = {"base_url": base, "host": host, "encoding": encoding, "resources": resources}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("index.html", html)
        z.writestr("manifest.json", json.dumps(manifest))
        for name, body in files:
            z.writestr(name, body)
    return buf.getvalue(), {"host": host, "resources": len(files), "skipped": skipped, "title": refs.title.strip()}
