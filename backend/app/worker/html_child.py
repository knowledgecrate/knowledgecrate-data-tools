"""Render HTML to PDF with WeasyPrint in a resource-limited child process (started through sandbox.run).

    python -P -m app.worker.html_child <bundle_dir> <out.pdf> <meta.json> <page_css>

The bundle holds index.html and, for web pages, manifest.json + res/N files fetched by the API.
WeasyPrint gets a URL fetcher that serves only those files and data: URIs. Nothing else is ever
read: no file:// paths on this machine and no network (the worker has none anyway). JavaScript is
never run by WeasyPrint. On a problem with the input: one message on stderr, exit code 2.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def fail(msg: str) -> None:
    print(msg, file=sys.stderr)
    sys.exit(2)


def make_fetcher(bundle: Path, resources: dict[str, dict]):
    from weasyprint.urls import URLFetcher, URLFetcherResponse

    class BundleFetcher(URLFetcher):
        def fetch(self, url, headers=None):
            if url.startswith("data:"):
                return super().fetch(url, headers)
            hit = resources.get(url.split("#", 1)[0])
            if not hit:
                raise ValueError("not in bundle")  # WeasyPrint skips the resource
            return URLFetcherResponse(url, body=(bundle / hit["file"]).read_bytes(),
                                      headers={"Content-Type": hit.get("type") or "application/octet-stream"})

    return BundleFetcher(allowed_protocols=("data",), allow_redirects=False)


def render(bundle_dir: str, out: str, meta: str, page_css: str) -> None:
    import logging

    from weasyprint import CSS, HTML

    logging.getLogger("weasyprint").setLevel(logging.ERROR)
    bundle = Path(bundle_dir)
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8")) if (bundle / "manifest.json").exists() else {}
    base = manifest.get("base_url") or "https://local.invalid/"
    fetcher = make_fetcher(bundle, manifest.get("resources") or {})
    try:
        doc = HTML(filename=None, string=None, file_obj=(bundle / "index.html").open("rb"), base_url=base,
                   url_fetcher=fetcher, encoding=manifest.get("encoding")).render(stylesheets=[CSS(string=page_css)])
    except MemoryError:
        fail("The page is too large to convert on this server.")
    except Exception:
        fail("The HTML could not be converted.")
    if not doc.pages:
        fail("The page is empty.")
    if len(doc.pages) > 500:
        fail("The result would have more than 500 pages.")
    doc.write_pdf(out)
    title = ""
    try:
        title = (doc.metadata.title or "").strip()
    except Exception:  # noqa: BLE001
        pass
    Path(meta).write_text(json.dumps({"title": title[:200], "pages": len(doc.pages)}), encoding="utf-8")


if __name__ == "__main__":
    render(*sys.argv[1:5])
