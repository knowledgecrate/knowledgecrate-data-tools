"""Every job processor is executed against real files and real binaries."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import fitz
import pikepdf
import pytest
from PIL import Image

from app.worker.processors import PROCESSORS, In
from app.worker.sandbox import ToolError
from tests.helpers import make_docx, make_jpg, make_pdf, make_png, make_zip


@pytest.fixture
def work(tmp_path):
    d = tmp_path / "work"
    d.mkdir()
    return d


def f(tmp_path: Path, name: str, data: bytes, mime: str) -> In:
    p = tmp_path / name
    p.write_bytes(data)
    return In(p, name, mime)


PDF = "application/pdf"


def pages(path: Path) -> int:
    with pikepdf.open(path) as p:
        return len(p.pages)


def test_merge(tmp_path, work):
    out = PROCESSORS["pdf_merge"]([f(tmp_path, "a.pdf", make_pdf(2), PDF), f(tmp_path, "b.pdf", make_pdf(3), PDF)], {}, work)
    assert pages(out[0].path) == 5


def test_split_each_and_ranges(tmp_path, work):
    src = f(tmp_path, "a.pdf", make_pdf(4), PDF)
    z = PROCESSORS["pdf_split"]([src], {"mode": "each"}, work)[0]
    assert len(zipfile.ZipFile(z.path).namelist()) == 4
    w2 = tmp_path / "w2"; w2.mkdir()
    z = PROCESSORS["pdf_split"]([src], {"mode": "ranges", "ranges": "1-2;3-4"}, w2)[0]
    assert len(zipfile.ZipFile(z.path).namelist()) == 2


def test_select_reorder_rotate_insert(tmp_path, work):
    src = f(tmp_path, "a.pdf", make_pdf(5), PDF)
    assert pages(PROCESSORS["pdf_select"]([src], {"pages": "1,3", "action": "keep"}, work)[0].path) == 2
    w = tmp_path / "w2"; w.mkdir()
    assert pages(PROCESSORS["pdf_select"]([src], {"pages": "1-2", "action": "delete"}, w)[0].path) == 3
    w = tmp_path / "w3"; w.mkdir()
    out = PROCESSORS["pdf_reorder"]([src], {"order": "5,4,3,2,1"}, w)[0]
    assert "Page 5" in fitz.open(out.path)[0].get_text()
    w = tmp_path / "w3b"; w.mkdir()
    out = PROCESSORS["pdf_reorder"]([src], {"order": "3,1"}, w)[0]  # omitted pages are dropped
    assert pages(out.path) == 2 and "Page 3" in fitz.open(out.path)[0].get_text()
    with pytest.raises(ToolError):
        PROCESSORS["pdf_reorder"]([src], {"order": "1,1,2"}, w)
    w = tmp_path / "w4"; w.mkdir()
    out = PROCESSORS["pdf_rotate"]([src], {"angle": "90", "pages": "2"}, w)[0]
    with pikepdf.open(out.path) as p:
        assert int(p.pages[1].obj.get("/Rotate", 0)) == 90 and int(p.pages[0].obj.get("/Rotate", 0)) == 0
    w = tmp_path / "w4b"; w.mkdir()
    out = PROCESSORS["pdf_rotate"]([src], {"angle": "90", "pages": "", "rotations": "1:180,3:270"}, w)[0]
    with pikepdf.open(out.path) as p:
        assert [int(p.pages[i].obj.get("/Rotate", 0)) for i in range(5)] == [180, 0, 270, 0, 0]
    for bad in ("9:90", "1:45", "1:90;2:90"):
        with pytest.raises(ToolError):
            PROCESSORS["pdf_rotate"]([src], {"angle": "90", "rotations": bad}, w)
    w = tmp_path / "w5"; w.mkdir()
    out = PROCESSORS["pdf_insert"]([src, f(tmp_path, "b.pdf", make_pdf(2, "Ins"), PDF)], {"after_page": 1}, w)[0]
    assert pages(out.path) == 7 and "Ins 1" in fitz.open(out.path)[1].get_text()


def test_protect_unlock(tmp_path, work):
    src = f(tmp_path, "a.pdf", make_pdf(1), PDF)
    prot = PROCESSORS["pdf_protect"]([src], {"password": "s3cret!!"}, work)[0]
    with pytest.raises(pikepdf.PasswordError):
        pikepdf.open(prot.path)
    w = tmp_path / "w2"; w.mkdir()
    with pytest.raises(ToolError, match="Incorrect"):
        PROCESSORS["pdf_unlock"]([In(prot.path, "p.pdf", PDF)], {"password": "wrong"}, w)
    out = PROCESSORS["pdf_unlock"]([In(prot.path, "p.pdf", PDF)], {"password": "s3cret!!"}, w)[0]
    assert pages(out.path) == 1
    # other tools refuse encrypted input with a helpful message
    w = tmp_path / "w3"; w.mkdir()
    with pytest.raises(ToolError, match="password"):
        PROCESSORS["pdf_merge"]([In(prot.path, "p.pdf", PDF), src], {}, w)


def test_compress_ghostscript(tmp_path, work):
    src = f(tmp_path, "a.pdf", make_pdf(3), PDF)
    out = PROCESSORS["pdf_compress"]([src], {"level": "screen"}, work)[0]
    assert pages(out.path) == 3 and out.path.stat().st_size <= src.path.stat().st_size


def _photo_pdf(n_pages: int = 3, side: int = 1600) -> bytes:
    """PDF whose size is dominated by noisy full-page photos (stored losslessly, so it is large)."""
    import os

    doc = fitz.open()
    for _ in range(n_pages):
        img = Image.frombytes("RGB", (side, side), os.urandom(side * side * 3)).resize((side, side))
        buf = io.BytesIO(); img.save(buf, "PNG")
        doc.new_page(width=595, height=595).insert_image(fitz.Rect(0, 0, 595, 595), stream=buf.getvalue())
    return doc.tobytes()


def test_compress_to_target_size(tmp_path, work):
    from app.worker.processors import Result

    big = f(tmp_path, "photo.pdf", _photo_pdf(), PDF)
    assert big.path.stat().st_size > 5_000_000
    target = 400 * 1024
    out = PROCESSORS["pdf_compress"]([big], {"level": "target", "target_kb": 400}, work)
    assert isinstance(out, Result) and out.note.startswith("Compressed to")
    assert out[0].path.stat().st_size <= target and pages(out[0].path) == 3
    # already small: delivered as is, with a note saying so
    w = tmp_path / "w2"; w.mkdir()
    out = PROCESSORS["pdf_compress"]([f(tmp_path, "a.pdf", make_pdf(2), PDF)], {"level": "target", "target_kb": 500}, w)
    assert "already under 500 KB" in out.note and pages(out[0].path) == 2
    # mostly text: cannot reach a tiny target; smallest readable result plus an honest note, never larger than the input
    text = fitz.open()
    for i in range(60):
        text.new_page().insert_text((40, 60), "\n".join(f"Line {i}-{k} " + "lorem ipsum dolor " * 5 for k in range(45)), fontsize=8)
    src = f(tmp_path, "text.pdf", text.tobytes(), PDF)
    w = tmp_path / "w3"; w.mkdir()
    out = PROCESSORS["pdf_compress"]([src], {"level": "target", "target_kb": 10}, w)
    assert out.note.startswith("Couldn't reach 10 KB") and out[0].path.stat().st_size <= src.path.stat().st_size
    assert pages(out[0].path) == 60
    w = tmp_path / "w4"; w.mkdir()
    with pytest.raises(ToolError, match="at least 10 KB"):
        PROCESSORS["pdf_compress"]([src], {"level": "target"}, w)


def test_conditional_options_are_dropped_when_not_applicable():
    from app.services.options import validate_options
    from app.tools.registry import TOOLS_BY_SLUG

    t = TOOLS_BY_SLUG["compress-pdf"]
    assert validate_options(t, {"level": "ebook", "target_kb": 300}) == {"level": "ebook"}
    assert validate_options(t, {"level": "target", "target_kb": 300}) == {"level": "target", "target_kb": 300}
    assert validate_options(t, {"level": "target"})["target_kb"] == 500
    ocr = TOOLS_BY_SLUG["ocr-pdf"]  # "!eng": shown for every language except English
    assert validate_options(ocr, {"language": "eng", "with_english": True}) == {"language": "eng"}
    assert validate_options(ocr, {"language": "hin"}) == {"language": "hin", "with_english": True}
    assert {"option": "level", "value": "target"} == next(o for o in t.public()["options"] if o["name"] == "target_kb")["show_if"]


def test_pdf_to_images_and_back(tmp_path, work):
    z = PROCESSORS["pdf_to_images"]([f(tmp_path, "a.pdf", make_pdf(2), PDF)], {"format": "png", "dpi": "72"}, work)[0]
    names = zipfile.ZipFile(z.path).namelist()
    assert len(names) == 2 and names[0].endswith(".png")
    w = tmp_path / "w2"; w.mkdir()
    out = PROCESSORS["images_to_pdf"]([f(tmp_path, "x.png", make_png(), "image/png"), f(tmp_path, "y.jpg", make_jpg(), "image/jpeg")], {"page_size": "a4"}, w)[0]
    assert pages(out.path) == 2


def test_pdf_to_office(tmp_path, work):
    src = f(tmp_path, "a.pdf", make_pdf(2, "Hello"), PDF)
    from docx import Document
    from openpyxl import load_workbook
    from pptx import Presentation

    d = PROCESSORS["pdf_to_docx"]([src], {}, work)[0]
    assert "Hello 1" in "\n".join(p.text for p in Document(d.path).paragraphs)
    w = tmp_path / "w2"; w.mkdir()
    x = PROCESSORS["pdf_to_xlsx"]([src], {}, w)[0]
    assert any("Hello" in str(c.value) for row in load_workbook(x.path).active.iter_rows() for c in row)
    w = tmp_path / "w3"; w.mkdir()
    p = PROCESSORS["pdf_to_pptx"]([src], {}, w)[0]
    assert len(Presentation(p.path).slides) == 2


def test_word_to_pdf_libreoffice(tmp_path, work):
    out = PROCESSORS["office_to_pdf"]([f(tmp_path, "doc.docx", make_docx("Converted by LibreOffice"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")], {}, work)[0]
    assert "Converted by LibreOffice" in fitz.open(out.path)[0].get_text()


def test_ocr_tesseract(tmp_path, work):
    doc = fitz.open()
    pg = doc.new_page()
    pg.insert_text((72, 120), "KNOWLEDGE CRATE OCR", fontsize=36)
    # rasterise so there's no text layer
    pix = pg.get_pixmap(dpi=150)
    img = fitz.open()
    ip = img.new_page(width=pg.rect.width, height=pg.rect.height)
    ip.insert_image(ip.rect, stream=pix.tobytes("png"))
    out = PROCESSORS["pdf_ocr"]([f(tmp_path, "scan.pdf", img.tobytes(), PDF)], {}, work)[0]
    assert "CRATE" in fitz.open(out.path)[0].get_text().upper()


def test_text_to_pdf(tmp_path, work):
    out = PROCESSORS["text_to_pdf"]([f(tmp_path, "a.txt", ("line\n" * 200).encode(), "text/plain")], {}, work)[0]
    assert pages(out.path) >= 2


def test_images(tmp_path, work):
    src = f(tmp_path, "a.png", make_png(100, 50), "image/png")
    r = PROCESSORS["image_resize"]([src], {"width": 50, "height": 0, "percent": 0, "keep_ratio": True}, work)[0]
    assert Image.open(r.path).size == (50, 25)
    w = tmp_path / "w2"; w.mkdir()
    c = PROCESSORS["image_crop"]([src], {"left": 10, "top": 10, "width": 20, "height": 15}, w)[0]
    assert Image.open(c.path).size == (20, 15)
    w = tmp_path / "w3"; w.mkdir()
    rot = PROCESSORS["image_rotate"]([src], {"angle": "90"}, w)[0]
    assert Image.open(rot.path).size == (50, 100)
    w = tmp_path / "w4"; w.mkdir()
    conv = PROCESSORS["image_convert"]([src, f(tmp_path, "b.jpg", make_jpg(), "image/jpeg")], {"format": "webp"}, w)[0]
    assert sorted(zipfile.ZipFile(conv.path).namelist()) == ["a.webp", "b.webp"]
    w = tmp_path / "w5"; w.mkdir()
    comp = PROCESSORS["image_compress"]([f(tmp_path, "c.jpg", make_jpg(400, 400), "image/jpeg")], {"quality": 30}, w)[0]
    assert Image.open(comp.path).format == "JPEG"
    w = tmp_path / "w6"; w.mkdir()
    with pytest.raises(ToolError):
        PROCESSORS["image_crop"]([src], {"left": 90, "top": 0, "width": 20, "height": 10}, w)


def test_image_strips_exif(tmp_path, work):
    from PIL import Image as I
    buf = io.BytesIO()
    im = I.new("RGB", (20, 20))
    exif = im.getexif()
    exif[0x010F] = "SecretCamera"
    im.save(buf, "JPEG", exif=exif)
    out = PROCESSORS["image_convert"]([f(tmp_path, "e.jpg", buf.getvalue(), "image/jpeg")], {"format": "jpeg"}, work)[0]
    assert 0x010F not in I.open(out.path).getexif()


def test_zip_roundtrip_and_limits(tmp_path, work):
    z = PROCESSORS["zip_create"]([f(tmp_path, "a.txt", b"A", "text/plain"), f(tmp_path, "b.txt", b"B", "text/plain")], {}, work)[0]
    w = tmp_path / "w2"; w.mkdir()
    outs = PROCESSORS["zip_extract"]([In(z.path, "a.zip", "application/zip")], {}, w)
    assert sorted(o.name for o in outs) == ["a.txt", "b.txt"]
    from app.services.validation import ValidationFailed
    w = tmp_path / "w3"; w.mkdir()
    with pytest.raises(ValidationFailed):
        PROCESSORS["zip_extract"]([f(tmp_path, "evil.zip", make_zip({"../../etc/x": b"x"}), "application/zip")], {}, w)
    w = tmp_path / "w4"; w.mkdir()
    with pytest.raises(ValidationFailed):  # 50 MB of zeros compresses ~1000:1
        PROCESSORS["zip_extract"]([f(tmp_path, "bomb.zip", make_zip({"z": b"\0" * 50_000_000}), "application/zip")], {}, w)


# ------------------------------------------------------------------ OCR languages
def test_every_advertised_ocr_language_is_installed():
    import subprocess

    from app.tools.registry import OCR_CHOICES
    from app.worker.processors import OCR_LANGUAGES

    installed = set(subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split()[1:])
    assert [c for c, _ in OCR_CHOICES] == list(OCR_LANGUAGES)
    assert set(OCR_LANGUAGES) <= installed, set(OCR_LANGUAGES) - installed


def _text_pdf_image(text: str, font: str) -> bytes:
    from PIL import ImageDraw, ImageFont

    img = Image.new("RGB", (1400, 260), "white")
    ImageDraw.Draw(img).text((40, 60), text, fill="black", font=ImageFont.truetype(font, 96))
    buf = io.BytesIO(); img.save(buf, "PNG")
    doc = fitz.open()
    doc.new_page(width=700, height=130).insert_image(fitz.Rect(0, 0, 700, 130), stream=buf.getvalue())
    return doc.tobytes()


@pytest.mark.parametrize("lang,text,font,expect", [
    ("hin", "भारत नगर कमल", "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf", "भारत"),
    ("rus", "Привет мир", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "Привет"),
])
def test_ocr_in_other_languages(tmp_path, work, lang, text, font, expect):
    src = f(tmp_path, "scan.pdf", _text_pdf_image(text, font), PDF)
    assert fitz.open(src.path)[0].get_text().strip() == ""  # image only, nothing to find before OCR
    out = PROCESSORS["pdf_ocr"]([src], {"language": lang, "with_english": False}, work)[0]
    assert expect in fitz.open(out.path)[0].get_text()
    w = tmp_path / "w2"; w.mkdir()
    out = PROCESSORS["pdf_ocr"]([src], {"language": lang, "with_english": True}, w)[0]  # lang+eng
    assert expect in fitz.open(out.path)[0].get_text()


def test_ocr_rejects_unknown_language(tmp_path, work):
    with pytest.raises(ToolError, match="not installed"):
        PROCESSORS["pdf_ocr"]([f(tmp_path, "a.pdf", make_pdf(1), PDF)], {"language": "xxx"}, work)


# ------------------------------------------------------------------ 7z / RAR
FIX = Path(__file__).parent / "fixtures" / "archives"


def _arc(tmp_path, name):
    p = tmp_path / name
    p.write_bytes((FIX / name).read_bytes())
    return In(p, name, "application/octet-stream")


def test_extract_7z_flattens_folders_and_types_previewable_files(tmp_path, work):
    out = PROCESSORS["archive_extract"]([_arc(tmp_path, "basic.7z")], {}, work)
    got = {o.name: (o.mime, o.path.read_bytes()) for o in out}
    assert set(got) == {"readme.txt", "docs_pic.png", "docs_sub_note.txt"}
    assert got["readme.txt"] == ("text/plain", b"hello seven\n")
    assert got["docs_pic.png"][0] == "image/png" and out.note is None
    assert all(o.path.parent == work / "x" for o in out)  # archive names never used as paths


def test_extract_rar4_and_rar5_skip_links(tmp_path, work):
    out = PROCESSORS["archive_extract"]([_arc(tmp_path, "rar.rar")], {}, work)
    assert sorted(o.name for o in out) == ["test.txt", "testdir_test.txt"]
    assert out.note.startswith("1 link in the archive was skipped")
    w = tmp_path / "w2"; w.mkdir()
    out = PROCESSORS["archive_extract"]([_arc(tmp_path, "rar5_multiple_files.rar")], {}, w)
    assert len(out) == 4 and all(o.path.stat().st_size == 4096 for o in out)
    w = tmp_path / "w3"; w.mkdir()
    out = PROCESSORS["archive_extract"]([_arc(tmp_path, "rar5_symlink.rar")], {}, w)
    assert [o.name for o in out] == ["file.txt"] and out.note.startswith("2 links")


@pytest.mark.parametrize("name,msg", [
    ("encrypted.7z", "Password-protected"), ("encrypted-headers.7z", "Password-protected"),
    ("rar_encryption_data.rar", "Password-protected"), ("rar_encryption_header.rar", "Password-protected"),
    ("bomb.7z", "more than 200 MB"), ("many.7z", "more than 200 files"),
])
def test_extract_archive_refusals(tmp_path, work, name, msg):
    with pytest.raises(ToolError, match=msg):
        PROCESSORS["archive_extract"]([_arc(tmp_path, name)], {}, work)
    assert sum(p.stat().st_size for p in work.rglob("*") if p.is_file()) < 250 * 1048576


def test_extract_damaged_archive(tmp_path, work):
    p = tmp_path / "bad.7z"
    p.write_bytes((FIX / "basic.7z").read_bytes()[:40] + b"\0" * 200)
    with pytest.raises(ToolError, match="damaged"):
        PROCESSORS["archive_extract"]([In(p, "bad.7z", "application/x-7z-compressed")], {}, work)


def test_archive_formats_recognised_by_content(tmp_path):
    from app.services.validation import sniff

    assert sniff(FIX / "basic.7z", ".zip") == "application/x-7z-compressed"
    assert sniff(FIX / "rar.rar", ".7z") == "application/vnd.rar"
    assert sniff(FIX / "rar5_multiple_files.rar", ".rar") == "application/vnd.rar"


def _transparent(mode: str) -> Image.Image:
    im = Image.new("RGBA", (60, 60), (0, 0, 0, 0))
    im.paste((255, 0, 0, 255), (20, 20, 40, 40))
    return im if mode == "RGBA" else im.convert(mode)


@pytest.mark.parametrize("mode,fmt", [("RGBA", "PNG"), ("LA", "PNG"), ("P", "PNG"), ("RGBA", "WEBP")])
def test_transparent_images_get_a_white_background(tmp_path, work, mode, fmt):
    buf = io.BytesIO()
    _transparent(mode).save(buf, fmt)
    src = f(tmp_path, f"logo.{fmt.lower()}", buf.getvalue(), f"image/{fmt.lower()}")
    out = PROCESSORS["images_to_pdf"]([src], {}, work)[0]
    pix = fitz.open(out.path)[0].get_pixmap()
    assert min(pix.pixel(3, 3)) > 245, "transparent corner must be white"
    assert pix.pixel(pix.width // 2, pix.height // 2) != pix.pixel(3, 3), "the picture itself must still be there"


TEXTS = {"hindi": "नमस्ते दुनिया, यह एक परीक्षण है।", "bengali": "আমার সোনার বাংলা", "tamil": "வணக்கம் உலகம்",
         "urdu": "یہ ایک آزمائش ہے", "chinese": "你好，世界", "japanese": "こんにちは世界", "korean": "안녕하세요 세계",
         "russian": "Привет, мир", "symbols": "Price: €50 – “quoted”"}


@pytest.mark.parametrize("name", TEXTS)
def test_text_to_pdf_prints_every_script(tmp_path, work, name):
    out = PROCESSORS["text_to_pdf"]([f(tmp_path, "a.txt", f"Title\n\n{TEXTS[name]}\n<b>&amp;".encode(), "text/plain")], {}, work)[0]
    doc = fitz.open(out.path)
    text = doc[0].get_text()
    assert "Title" in text and "<b>&amp;" in text, "text must be printed as typed, never read as HTML"
    assert "?" not in text and "\ufffd" not in text
    # glyph 0 is the empty "missing letter" box
    missing = [c for t in doc[0].get_texttrace() for c in t["chars"] if c[1] == 0 and not chr(c[0]).isspace()]
    assert not missing
    if name not in ("urdu", "bengali", "tamil", "hindi"):  # joined scripts are extracted in drawing order
        assert TEXTS[name] in text


def _noisy_photo(w, h):
    import random

    random.seed(7)
    im = Image.new("RGB", (w, h))
    im.putdata([(random.randrange(256), (x * 3) % 256, (y * 5) % 256) for y in range(h) for x in range(w)])
    b = io.BytesIO()
    im.save(b, "JPEG", quality=95)
    return b.getvalue()


def test_compress_image_to_target_kb(tmp_path):
    big = _noisy_photo(900, 700)
    assert len(big) > 300 * 1024
    w = tmp_path / "t1"; w.mkdir()
    res = PROCESSORS["image_compress"]([f(tmp_path, "photo.jpg", big, "image/jpeg")], {"mode": "target", "target_kb": 20, "as_jpg": True}, w)
    out = res[0]
    assert out.path.stat().st_size <= 20 * 1024 and out.name == "photo-20kb.jpg"
    assert Image.open(out.path).size != (900, 700)  # noise can't fit by quality alone
    assert res.note.startswith("It is under 20 KB. Its width and height were reduced as well, because lowering quality alone")
    w = tmp_path / "t1b"; w.mkdir()
    res = PROCESSORS["image_compress"]([f(tmp_path, f"n{i}.jpg", big, "image/jpeg") for i in range(2)], {"mode": "target", "target_kb": 20, "as_jpg": True}, w)
    assert res.note.startswith("Both are under 20 KB. Both had their width and height reduced as well, because")
    # a target the photo already fits keeps its size and says so
    w = tmp_path / "t2"; w.mkdir()
    small = make_jpg(300, 200)
    res = PROCESSORS["image_compress"]([f(tmp_path, "s.jpg", small, "image/jpeg")], {"mode": "target", "target_kb": 100}, w)
    assert Image.open(res[0].path).size == (300, 200) and "original width and height" in res.note
    # PNG kept as PNG, several files zipped, each under the target
    w = tmp_path / "t3"; w.mkdir()
    pngs = [f(tmp_path, f"p{i}.png", make_png(600, 400, (i * 40, 90, 200)), "image/png") for i in range(2)]
    res = PROCESSORS["image_compress"](pngs, {"mode": "target", "target_kb": 30, "as_jpg": False}, w)
    z = zipfile.ZipFile(res[0].path)
    assert sorted(z.namelist()) == ["p0-30kb.png", "p1-30kb.png"] and all(i.file_size <= 30 * 1024 for i in z.infolist())
    with pytest.raises(ToolError):
        PROCESSORS["image_compress"]([f(tmp_path, "x.jpg", small, "image/jpeg")], {"mode": "target", "target_kb": 2}, w)


def test_exam_signature_and_photo(tmp_path):
    from PIL import ImageDraw

    im = Image.new("RGB", (1600, 1200), (250, 250, 248))
    d = ImageDraw.Draw(im)
    d.line([(500, 600), (700, 520), (900, 650), (1100, 560)], fill=(20, 30, 120), width=9)
    b = io.BytesIO(); im.save(b, "JPEG", quality=92)
    w = tmp_path / "e1"; w.mkdir()
    res = PROCESSORS["exam_photo_signature"]([f(tmp_path, "sig.jpg", b.getvalue(), "image/jpeg")],
                                             {"kind": "signature", "width_mm": 60, "height_mm": 20, "dpi": "300", "min_kb": 10, "max_kb": 20, "trim": True}, w)
    out = Image.open(res[0].path)
    size = res[0].path.stat().st_size
    assert out.size == (709, 236) and out.format == "JPEG" and 10 * 1024 <= size <= 20 * 1024, (out.size, size)
    assert round(out.info["dpi"][0]) == 300 and res[0].name == "sig-signature-6x2cm.jpg"
    # trimmed: this wide signature now spans nearly the whole width (ink near both side edges)
    px = out.convert("L")
    assert min(px.crop((0, 0, 70, 236)).getdata()) < 120 and min(px.crop((639, 0, 709, 236)).getdata()) < 120
    w = tmp_path / "e2"; w.mkdir()
    blank = Image.new("RGB", (800, 600), "white"); b = io.BytesIO(); blank.save(b, "PNG")
    with pytest.raises(ToolError):
        PROCESSORS["exam_photo_signature"]([f(tmp_path, "b.png", b.getvalue(), "image/png")], {"kind": "signature", "width_mm": 60, "height_mm": 20, "dpi": "300", "min_kb": 10, "max_kb": 20}, w)
    res = PROCESSORS["exam_photo_signature"]([f(tmp_path, "p.jpg", _noisy_photo(800, 1000), "image/jpeg")],
                                             {"kind": "photo", "width_mm": 35, "height_mm": 45, "dpi": "200", "min_kb": 20, "max_kb": 50}, w)
    p = Image.open(res[0].path)
    assert p.size == (276, 354) and 20 * 1024 <= res[0].path.stat().st_size <= 50 * 1024


def test_exam_photo_square_at_35x45_mm_and_the_crop_box(tmp_path):
    opts = {"kind": "photo", "width_mm": 35, "height_mm": 45, "dpi": "300", "min_kb": 20, "max_kb": 50}
    w = tmp_path / "sq"; w.mkdir()
    res = PROCESSORS["exam_photo_signature"]([f(tmp_path, "face.jpg", _noisy_photo(1000, 1000), "image/jpeg")], opts, w)
    p, size = Image.open(res[0].path), res[0].path.stat().st_size
    assert p.size == (413, 531) and 20 * 1024 <= size <= 50 * 1024, (p.size, size)
    assert res[0].name == "face-photo-3.5x4.5cm.jpg"
    # the box the user placed is used instead of the centre: red on the left, blue on the right, box on the blue
    im = Image.new("RGB", (1000, 1000), (220, 20, 20))
    im.paste((20, 20, 220), (500, 0, 1000, 1000))
    b = io.BytesIO(); im.save(b, "PNG")
    w = tmp_path / "box"; w.mkdir()
    res = PROCESSORS["exam_photo_signature"]([f(tmp_path, "two.png", b.getvalue(), "image/png")],
                                             {**opts, "crop_left": 600, "crop_top": 100, "crop_width": 350, "crop_height": 450}, w)
    r, g, bl = Image.open(res[0].path).convert("RGB").resize((1, 1), Image.BOX).getpixel((0, 0))
    assert bl > 180 and r < 60, (r, g, bl)
    # a box partly outside the picture is kept inside it
    w = tmp_path / "out"; w.mkdir()
    res = PROCESSORS["exam_photo_signature"]([f(tmp_path, "two.png", b.getvalue(), "image/png")],
                                             {**opts, "crop_left": 800, "crop_top": 700, "crop_width": 700, "crop_height": 900}, w)
    assert Image.open(res[0].path).size == (413, 531)


def test_pdf_to_pptx_fits_each_page_without_stretching(tmp_path, work):
    from pptx import Presentation
    doc = fitz.open()
    doc.new_page(width=842, height=595)  # landscape A4 sets the slide shape
    doc.new_page(width=595, height=842)  # a portrait page must keep its shape
    src = f(tmp_path, "mixed.pdf", doc.tobytes(), "application/pdf")
    prs = Presentation(PROCESSORS["pdf_to_pptx"]([src], {}, work)[0].path)
    assert (prs.slide_width, prs.slide_height) == (842 * 12700, 595 * 12700)
    first, second = (s.shapes[0] for s in prs.slides)
    assert (first.left, first.top, first.width, first.height) == (0, 0, prs.slide_width, prs.slide_height)
    assert second.height == prs.slide_height and abs(second.width / second.height - 595 / 842) < 0.01
    assert abs(second.left - (prs.slide_width - second.width) // 2) <= 1 and second.top == 0
