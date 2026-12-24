"""Stamp PDF, Redact PDF and Remove image background: real processing on generated files."""
from __future__ import annotations

import io
import json
from pathlib import Path

import fitz
import pytest
from PIL import Image, ImageDraw

from app.worker import processors as P
from app.worker.processors import In, ToolError

PDF = "application/pdf"


def pdf_file(tmp: Path, pages: list[str], name="doc.pdf", rotate=0, meta=True) -> In:
    doc = fitz.open()
    for text in pages:
        p = doc.new_page()
        y = 72
        for line in text.split("\n"):
            p.insert_text((72, y), line, fontsize=12)
            y += 20
        if rotate:
            p.set_rotation(rotate)
    if meta:
        doc.set_metadata({"author": "Someone Private", "title": "Payroll"})
    path = tmp / name
    doc.save(path)
    return In(path, name, PDF)


def text_of(path: Path) -> list[str]:
    return [p.get_text() for p in fitz.open(path)]


# ---------------------------------------------------------------- stamp
def test_stamp_goes_on_the_chosen_pages_with_the_date(tmp_path):
    f = pdf_file(tmp_path, ["Invoice 1", "Terms", "Signature page"])
    out = P.pdf_stamp([f], {"stamp": "paid", "date": "custom", "date_text": "23 Dec 2026", "which": "first", "tilt": True}, tmp_path)
    pages = text_of(out[0].path)
    assert "PAID" in pages[0] and "23 Dec 2026" in pages[0]
    assert "PAID" not in pages[1] and "PAID" not in pages[2]
    assert out.note == "Stamped 1 page." and out[0].name == "doc-stamped.pdf"
    out = P.pdf_stamp([f], {"stamp": "custom", "text": "स्वीकृत  OK", "date": "none", "which": "custom", "pages": "2-3",
                            "position": "bottom-left", "size": "large", "tilt": False}, tmp_path)
    pages = text_of(out[0].path)
    # (Indic text is drawn correctly; text extraction may misread its first cluster, so check the rest)
    assert "वीकृत OK" in pages[1].replace("\n", " ") and "वीकृत" in pages[2] and "वीकृत" not in pages[0]
    # the stamp sits in the chosen corner
    page = fitz.open(out[0].path)[1]
    r = page.search_for("OK")[0]
    assert r.x0 < page.rect.width / 2 and r.y0 > page.rect.height / 2
    today = P.pdf_stamp([f], {"stamp": "received", "date": "today", "which": "all"}, tmp_path)
    assert all(P._today_ist() in t for t in text_of(today[0].path))
    for bad, msg in [({"stamp": "custom", "text": "  "}, "Type the text"), ({"stamp": "nope"}, "Choose a stamp"),
                     ({"which": "custom", "pages": ""}, "Enter the pages")]:
        with pytest.raises(ToolError, match=msg):
            P.pdf_stamp([f], bad, tmp_path)


# ---------------------------------------------------------------- redaction
def test_redaction_removes_the_text_not_just_covers_it(tmp_path):
    f = pdf_file(tmp_path, ["Name: Asha Verma\nEmail: asha.verma@example.com\nPhone: +91 98765 43210\nPAN: ABCDE1234F\n"
                            "Aadhaar: 2345 6789 0124\nCard: 4111 1111 1111 1111\nRandom: 1234 5678 9012\nProject SECRET plan",
                            "Second page keeps everything"])
    assert P.verhoeff_ok("234567890124") and not P.verhoeff_ok("123456789012") and P.luhn_ok("4111111111111111")
    out = P.pdf_redact([f], {"words": "secret, Asha", "emails": True, "phones": True, "ids": True}, tmp_path)
    t = text_of(out[0].path)
    for gone in ("asha.verma@example.com", "98765", "ABCDE1234F", "2345 6789 0124", "4111", "SECRET", "Asha"):
        assert gone not in t[0], gone
    assert "Verma" in t[0] and "1234 5678 9012" in t[0] and "plan" in t[0]  # not a valid Aadhaar: kept
    assert t[1].strip() == "Second page keeps everything"
    doc = fitz.open(out[0].path)
    assert not doc.metadata.get("author") and not doc.metadata.get("title")
    assert "Blacked out" in out.note and "on 1 page" in out.note
    # the redaction is permanent: no annotation left to remove, and black fill drawn
    assert not list(doc[0].annots())


def test_boxes_drawn_on_the_page_remove_what_is_under_them(tmp_path):
    f = pdf_file(tmp_path, ["Keep this line\nHide this line\nKeep this too"], rotate=90)
    page = fitz.open(f.path)[0]
    page.remove_rotation()
    r = page.search_for("Hide this line")[0]
    W, H = page.rect.width, page.rect.height
    # the preview shows the page as seen (rotated); fractions of the visible page
    area = [{"page": 1, "x": (r.x0 - 2) / W, "y": (r.y0 - 2) / H, "w": (r.width + 4) / W, "h": (r.height + 4) / H}]
    out = P.pdf_redact([f], {"areas": json.dumps(area)}, tmp_path)
    t = text_of(out[0].path)[0]
    assert "Hide" not in t and "Keep this line" in t and "Keep this too" in t
    with pytest.raises(ToolError, match="could not be read"):
        P.pdf_redact([f], {"areas": json.dumps([{"page": 9, "x": 0, "y": 0, "w": 1, "h": 1}])}, tmp_path)
    with pytest.raises(ToolError, match="Draw boxes"):
        P.pdf_redact([f], {}, tmp_path)


def test_redacting_words_on_a_scan_explains_what_to_do(tmp_path):
    doc = fitz.open()
    doc.new_page()  # a page with no text, like a scan
    path = tmp_path / "scan.pdf"
    doc.save(path)
    with pytest.raises(ToolError, match="run OCR PDF first"):
        P.pdf_redact([In(path, "scan.pdf", PDF)], {"words": "name"}, tmp_path)


# ---------------------------------------------------------------- background removal
def scene(tmp: Path, name="photo.jpg") -> In:
    W, H = 1200, 900
    bg = Image.blend(Image.effect_noise((W, H), 40).convert("RGB"), Image.new("RGB", (W, H), (90, 140, 200)), 0.6)
    d = ImageDraw.Draw(bg)
    d.ellipse((400, 250, 800, 650), fill=(200, 40, 40))
    d.rectangle((560, 150, 640, 260), fill=(60, 120, 30))
    path = tmp / name
    bg.save(path, "JPEG", quality=92)
    return In(path, name, "image/jpeg")


@pytest.mark.skipif(not Path(P.BG_MODEL).exists(), reason="model is built into the worker image")
def test_background_is_removed_and_can_be_replaced(tmp_path):
    f = scene(tmp_path)
    out = P.image_remove_bg([f], {"background": "transparent"}, tmp_path)
    assert out[0].mime == "image/png" and out[0].name == "photo-no-bg.png"
    im = Image.open(out[0].path)
    assert im.mode == "RGBA" and im.size == (1200, 900)
    assert im.getpixel((600, 450))[3] > 240 and im.getpixel((40, 40))[3] < 15 and im.getpixel((1160, 860))[3] < 15
    out = P.image_remove_bg([f], {"background": "colour", "colour": "#1e90ff", "crop": True}, tmp_path)
    im = Image.open(out[0].path)
    assert im.mode == "RGB" and im.width < 600 and im.height < 600  # cropped to the subject
    corner = im.getpixel((2, im.height - 3))
    assert abs(corner[0] - 0x1e) < 30 and abs(corner[2] - 0xff) < 30
    with pytest.raises(ToolError, match="#RRGGBB"):
        P.image_remove_bg([f], {"background": "colour", "colour": "blue"}, tmp_path)
