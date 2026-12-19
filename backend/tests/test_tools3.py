"""Watermark, page numbers, PDF to text; malware scanning of uploads (fake clamd speaking INSTREAM); admin usage."""
from __future__ import annotations

import io
import json
import socket
import struct
import threading
from pathlib import Path

import fitz
import pytest
from PIL import Image
from sqlalchemy import select

from app.models import AuditLog, Job, MalwareScanResult
from app.services import malware, settings_store
from app.worker.processors import PROCESSORS, In, Result
from app.worker.sandbox import ToolError
from tests.helpers import make_pdf, make_png
from tests.test_admin import admin_login, make_user

PDF = "application/pdf"
EICAR = rb"X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


@pytest.fixture
def work(tmp_path):
    d = tmp_path / "work"
    d.mkdir()
    return d


def f(tmp_path: Path, name: str, data: bytes, mime: str) -> In:
    p = tmp_path / name
    p.write_bytes(data)
    return In(p, name, mime)


def _rotated_pdf() -> bytes:
    d = fitz.open()
    d.new_page().insert_text((72, 72), "First page")
    p = d.new_page()
    p.insert_text((72, 72), "Second page")
    p.set_rotation(90)
    return d.tobytes()


def test_text_watermark_all_positions_and_scripts(tmp_path, work):
    src = f(tmp_path, "a.pdf", _rotated_pdf(), PDF)
    for i, pos in enumerate(("diagonal", "center", "top", "bottom", "tiled")):
        w = tmp_path / f"w{i}"; w.mkdir()
        out = PROCESSORS["pdf_watermark"]([src], {"kind": "text", "text": "गोपनीय CONFIDENTIAL", "colour": "red", "position": pos,
                                                  "size": "medium", "opacity": 30, "layer": "over", "pages": ""}, w)
        doc = fitz.open(out[0].path)
        assert out[0].name == "a-watermarked.pdf" and len(doc) == 2
        assert out[0].path.stat().st_size < 150_000, pos  # fonts subset, not embedded whole
        for page in doc:
            t = page.get_text()
            assert "CONFIDENTIAL" in t and "गोपनीय" in t, pos
        assert "First page" in doc[0].get_text() and "Second page" in doc[1].get_text()
    # only selected pages
    w = tmp_path / "sel"; w.mkdir()
    out = PROCESSORS["pdf_watermark"]([src], {"kind": "text", "text": "DRAFT", "pages": "2"}, w)
    doc = fitz.open(out[0].path)
    assert "DRAFT" not in doc[0].get_text() and "DRAFT" in doc[1].get_text()
    with pytest.raises(ToolError):
        PROCESSORS["pdf_watermark"]([src], {"kind": "text", "text": "   "}, w)


def test_image_watermark_needs_one_pdf_and_one_image(tmp_path, work):
    b = io.BytesIO()
    Image.new("RGBA", (200, 80), (0, 120, 255, 255)).save(b, "PNG")
    pdf, logo = f(tmp_path, "a.pdf", make_pdf(2), PDF), f(tmp_path, "logo.png", b.getvalue(), "image/png")
    out = PROCESSORS["pdf_watermark"]([logo, pdf], {"kind": "image", "position": "bottom", "opacity": 50}, work)  # any order
    doc = fitz.open(out[0].path)
    assert all(p.get_images() for p in doc)
    with pytest.raises(ToolError, match="one image"):
        PROCESSORS["pdf_watermark"]([pdf], {"kind": "image"}, work)
    with pytest.raises(ToolError, match="exactly one PDF"):
        PROCESSORS["pdf_watermark"]([pdf, pdf], {"kind": "text", "text": "X"}, work)


def test_page_numbers(tmp_path, work):
    res = PROCESSORS["pdf_page_numbers"]([f(tmp_path, "r.pdf", make_pdf(4), PDF)],
                                         {"position": "bottom-right", "format": "page_n_of", "start_at": 1, "skip_first": True,
                                          "font_size": 11, "margin_mm": 12}, work)
    assert isinstance(res, Result) and "3 pages (1 to 3)" in res.note
    doc = fitz.open(res[0].path)
    assert "of 3" not in doc[0].get_text()  # cover not numbered
    assert "Page 1 of 3" in doc[1].get_text() and "Page 3 of 3" in doc[3].get_text()
    # text sits in the bottom-right corner
    words = [w for w in doc[1].get_text("words") if w[4] == "3"]
    assert words and words[0][0] > doc[1].rect.width / 2 and words[0][1] > doc[1].rect.height * 0.85
    assert res[0].path.stat().st_size < 150_000  # fonts subset, not embedded whole
    w2 = tmp_path / "w2"; w2.mkdir()
    res = PROCESSORS["pdf_page_numbers"]([f(tmp_path, "rot.pdf", _rotated_pdf(), PDF)], {"position": "top-center", "format": "dash", "start_at": 7}, w2)
    assert "- 8 -" in fitz.open(res[0].path)[1].get_text()


def test_pdf_to_text(tmp_path, work):
    d = fitz.open()
    d.new_page().insert_text((72, 72), "Hello text")
    d.new_page()  # blank / scanned-looking page
    d.new_page().insert_text((72, 72), "Third page")
    res = PROCESSORS["pdf_to_text"]([f(tmp_path, "t.pdf", d.tobytes(), PDF)], {"pages": "", "page_breaks": True}, work)
    txt = res[0].path.read_text(encoding="utf-8")
    assert res[0].name == "t.txt" and "===== Page 1 =====" in txt and "Hello text" in txt and "Third page" in txt
    assert "1 page has no text" in res.note
    blank = fitz.open(); blank.new_page()
    with pytest.raises(ToolError, match="OCR"):
        PROCESSORS["pdf_to_text"]([f(tmp_path, "b.pdf", blank.tobytes(), PDF)], {}, work)


# ------------------------------------------------------------------ malware scanning
class FakeClamd:
    """Speaks clamd's zINSTREAM / zPING / zVERSION; flags the EICAR test string."""

    def __init__(self, broken=False):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self.broken = broken
        self.scanned = 0
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            with c:
                cmd = b""
                while not cmd.endswith(b"\0"):
                    cmd += c.recv(1)
                if cmd == b"zPING\0":
                    c.sendall(b"PONG\0"); continue
                if cmd == b"zVERSION\0":
                    c.sendall(b"ClamAV 1.4.7/99999/test\0"); continue
                data = b""
                while True:
                    n = struct.unpack("!L", self._exact(c, 4))[0]
                    if n == 0:
                        break
                    data += self._exact(c, n)
                self.scanned += 1
                if self.broken:
                    c.sendall(b"INSTREAM size limit exceeded. ERROR\0")
                else:
                    c.sendall(b"stream: Eicar-Test-Signature FOUND\0" if EICAR in data else b"stream: OK\0")

    @staticmethod
    def _exact(c, n):
        b = b""
        while len(b) < n:
            part = c.recv(n - len(b))
            if not part:
                raise OSError
            b += part
        return b

    def close(self):
        self.sock.close()


@pytest.fixture
def clamd(monkeypatch):
    from app.config import get_settings

    srv = FakeClamd()
    monkeypatch.setattr(get_settings(), "clamav_host", "127.0.0.1")
    monkeypatch.setattr(get_settings(), "clamav_port", srv.port)
    yield srv
    srv.close()


def upload(client, name, data, mime, tool="pdf-to-text"):
    return client.post("/api/v1/jobs", data={"tool": tool, "options": "{}"}, files=[("files", (name, data, mime))])


def test_scanner_client(clamd, tmp_path):
    p = tmp_path / "x"
    p.write_bytes(b"hello" * 100000)
    assert malware.ping() and malware.version().startswith("ClamAV") and malware.scan_file(p).verdict == "clean"
    p.write_bytes(EICAR)
    assert malware.scan_file(p) == malware.Scan("infected", "Eicar-Test-Signature")


def test_infected_upload_refused_clean_recorded(client, db, clamd, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    r = upload(client, "ok.pdf", make_pdf(1), PDF)
    assert r.status_code == 201
    scan = db.execute(select(MalwareScanResult)).scalar_one()
    assert scan.verdict == "clean" and scan.scanner == "clamav"
    # EICAR inside a PDF-looking file: passes type checks, then the scanner stops it
    bad = make_pdf(1).replace(b"%%EOF", b"%" + EICAR + b"\n%%EOF")
    r = upload(client, "bad.pdf", bad, PDF)
    assert r.status_code == 400 and "malware" in r.json()["detail"] and "Eicar-Test-Signature" in r.json()["detail"]
    job = db.execute(select(Job).where(Job.state == "FAILED")).scalar_one()
    from app.services import storage
    assert not (storage.root() / "uploads" / str(job.id)).exists()  # deleted
    log = db.execute(select(AuditLog).where(AuditLog.action == "upload.malware_blocked")).scalar_one()
    assert log.details["signature"] == "Eicar-Test-Signature" and "bad.pdf" not in json.dumps(log.details)


def test_scanner_down_policy(client, db, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()  # nothing listening
    monkeypatch.setattr(get_settings(), "clamav_host", "127.0.0.1")
    monkeypatch.setattr(get_settings(), "clamav_port", port)
    assert upload(client, "a.pdf", make_pdf(1), PDF).status_code == 201  # default: accept unscanned
    assert db.execute(select(MalwareScanResult)).scalar_one().verdict == "error"
    settings_store.put(db, "malware", {"block_when_unavailable": True})
    db.commit()
    r = upload(client, "b.pdf", make_pdf(1), PDF)
    assert r.status_code == 503 and "malware" in r.json()["detail"]
    settings_store.put(db, "malware", {"scan_uploads": False, "block_when_unavailable": True})
    db.commit()
    assert upload(client, "c.pdf", make_pdf(1), PDF).status_code == 201


def test_admin_usage(client, db, clamd, monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)
    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    assert upload(client, "a.pdf", make_pdf(1), PDF).status_code == 201
    u = client.get("/api/v1/admin/system/usage?days=7").json()
    assert sum(d["jobs"] for d in u["per_day"]) == 1 and u["tools"][0]["tool"] == "pdf-to-text"
    assert u["malware"]["reachable"] and u["malware"]["scanned"] == 1 and u["malware"]["blocked"] == 0
    client.cookies.clear()
    assert client.get("/api/v1/admin/system/usage").status_code in (401, 403)
