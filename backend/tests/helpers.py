from __future__ import annotations

import io
import zipfile


def make_pdf(pages: int = 3, text: str = "Page") -> bytes:
    import fitz

    doc = fitz.open()
    for i in range(pages):
        p = doc.new_page()
        p.insert_text((72, 72), f"{text} {i + 1}", fontsize=24)
    return doc.tobytes()


def make_png(w: int = 64, h: int = 48, color=(200, 30, 120)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def make_jpg(w: int = 64, h: int = 48) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (w, h), (10, 200, 90)).save(buf, "JPEG")
    return buf.getvalue()


def make_docx(text: str = "Hello KnowledgeCrate") -> bytes:
    from docx import Document

    d = Document()
    d.add_heading("Test", 1)
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def make_zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in entries.items():
            z.writestr(n, b)
    return buf.getvalue()


def run_job_inline(job_id: str) -> None:
    """Run the Celery task body synchronously (no broker needed)."""
    from app.worker.tasks import process_job

    process_job.run(job_id)


def enroll_mfa(client, password: str) -> str:
    """Turn on two-factor for the signed-in user like the UI does; returns the TOTP secret."""
    import time

    from app.services import totp

    r = client.post("/api/v1/auth/mfa/setup", json={"password": password})
    assert r.status_code == 200, r.text
    secret = r.json()["secret"]
    r = client.post("/api/v1/auth/mfa/enable", json={"code": totp.code_at(secret, time.time())})
    assert r.status_code == 200, r.text
    client.recovery_codes = r.json()["recovery_codes"]
    return secret


def next_code(secret: str) -> str:
    """A code for the next 30 s step (the current one may already have been used: replay protection)."""
    import time

    from app.services import totp

    return totp.code_at(secret, time.time() + 30)
