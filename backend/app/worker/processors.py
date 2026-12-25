"""Real document/image processors. Each takes input files and returns output files.

Libraries: pikepdf (QPDF), PyMuPDF, Ghostscript, LibreOffice, Tesseract,
pdfplumber, python-docx, openpyxl, python-pptx, Pillow.
"""
from __future__ import annotations

import re

import io
import logging
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from app.config import get_settings
from app.services.options import OptionError, parse_pages
from app.services.validation import (ZIP_MAX_ENTRIES, ZIP_MAX_TOTAL, ValidationFailed, check_svg, check_zip_limits,
                                     register_image_formats)
from app.worker.sandbox import ToolError, run

log = logging.getLogger(__name__)


@dataclass
class In:
    path: Path
    name: str
    mime: str


@dataclass
class Out:
    path: Path
    name: str
    mime: str


class Result(list):
    """Outputs plus an optional note shown to the user with the result (no file names or content)."""

    def __init__(self, outs, note: str | None = None):
        super().__init__(outs)
        self.note = note


PDF_MIME = "application/pdf"
ZIP_MIME = "application/zip"


def stem(name: str) -> str:
    return Path(name).stem[:80] or "file"


def _zip(paths: list[tuple[Path, str]], dest: Path) -> Path:
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        seen: set[str] = set()
        for p, arc in paths:
            base, n = arc, 1
            while arc in seen:
                arc = f"{Path(base).stem}-{n}{Path(base).suffix}"
                n += 1
            seen.add(arc)
            z.write(p, arc)
    return dest


def _open_pdf(path: Path):
    import pikepdf

    try:
        return pikepdf.open(path)
    except pikepdf.PasswordError:
        raise ToolError("This PDF is password-protected. Unlock it first with the Unlock PDF tool.") from None
    except pikepdf.PdfError:
        raise ToolError("The PDF could not be read.") from None


def _pages(spec: str, n: int, allow_repeat: bool = False) -> list[int]:
    try:
        return parse_pages(spec, n, allow_repeat)
    except OptionError as e:
        raise ToolError(str(e)) from None


# ------------------------------------------------------------------ PDF
def pdf_merge(ins: list[In], o: dict, work: Path) -> list[Out]:
    import pikepdf

    out = pikepdf.new()
    for f in ins:
        with _open_pdf(f.path) as src:
            out.pages.extend(src.pages)
    dest = work / "merged.pdf"
    out.save(dest)
    return [Out(dest, "merged.pdf", PDF_MIME)]


def pdf_split(ins: list[In], o: dict, work: Path) -> list[Out]:
    import pikepdf

    f = ins[0]
    with _open_pdf(f.path) as src:
        n = len(src.pages)
        if o.get("mode") == "ranges":
            groups = [_pages(g, n) for g in (o.get("ranges") or "").split(";") if g.strip()]
            if not groups:
                raise ToolError("Enter at least one range, e.g. 1-3;4-6.")
        else:
            groups = [[i] for i in range(n)]
        parts = []
        for gi, g in enumerate(groups, 1):
            dst = pikepdf.new()
            for i in g:
                dst.pages.append(src.pages[i])
            label = f"page-{g[0] + 1}" if len(g) == 1 else f"part-{gi}"
            p = work / f"{label}.pdf"
            dst.save(p)
            parts.append((p, f"{stem(f.name)}-{label}.pdf"))
    dest = _zip(parts, work / "split.zip")
    return [Out(dest, f"{stem(f.name)}-split.zip", ZIP_MIME)]


def pdf_select(ins: list[In], o: dict, work: Path) -> list[Out]:
    import pikepdf

    f = ins[0]
    with _open_pdf(f.path) as src:
        n = len(src.pages)
        chosen = set(_pages(o["pages"], n))
        keep = sorted(chosen) if o.get("action") == "keep" else [i for i in range(n) if i not in chosen]
        if not keep:
            raise ToolError("That would leave the document with no pages.")
        dst = pikepdf.new()
        for i in keep:
            dst.pages.append(src.pages[i])
        dest = work / "out.pdf"
        dst.save(dest)
    suffix = "extracted" if o.get("action") == "keep" else "edited"
    return [Out(dest, f"{stem(f.name)}-{suffix}.pdf", PDF_MIME)]


def pdf_reorder(ins: list[In], o: dict, work: Path) -> list[Out]:
    import pikepdf

    f = ins[0]
    with _open_pdf(f.path) as src:
        n = len(src.pages)
        order = _pages(o["order"], n)
        if len(set(order)) != len(order):
            raise ToolError("Each page can appear only once.")
        dst = pikepdf.new()
        for i in order:
            dst.pages.append(src.pages[i])
        dest = work / "out.pdf"
        dst.save(dest)
    return [Out(dest, f"{stem(f.name)}-reordered.pdf", PDF_MIME)]


def pdf_insert(ins: list[In], o: dict, work: Path) -> list[Out]:
    import pikepdf

    main, extra = ins[0], ins[1]
    with _open_pdf(main.path) as a, _open_pdf(extra.path) as b:
        n = len(a.pages)
        at = int(o.get("after_page") or 0)
        if at > n:
            raise ToolError(f"The main PDF only has {n} pages.")
        dst = pikepdf.new()
        for i in range(at):
            dst.pages.append(a.pages[i])
        dst.pages.extend(b.pages)
        for i in range(at, n):
            dst.pages.append(a.pages[i])
        dest = work / "out.pdf"
        dst.save(dest)
    return [Out(dest, f"{stem(main.name)}-inserted.pdf", PDF_MIME)]


_ROTATIONS_RE = re.compile(r"^\d+:(90|180|270)(,\d+:(90|180|270))*$")


def _rotations(spec: str, n: int) -> dict[int, int]:
    """'1:90,3:180' -> {0: 90, 2: 180} (zero-based)."""
    spec = spec.replace(" ", "")
    if not _ROTATIONS_RE.match(spec):
        raise ToolError("Invalid per-page rotation list.")
    out: dict[int, int] = {}
    for part in spec.split(","):
        page, angle = (int(x) for x in part.split(":"))
        if not 1 <= page <= n:
            raise ToolError(f"Page {page} is out of range (1-{n}).")
        out[page - 1] = angle
    return out


def pdf_rotate(ins: list[In], o: dict, work: Path) -> list[Out]:
    f = ins[0]
    angle = int(o.get("angle") or 90)
    with _open_pdf(f.path) as pdf:
        n = len(pdf.pages)
        if o.get("rotations"):
            plan = _rotations(o["rotations"], n)
        else:
            plan = {i: angle for i in (_pages(o["pages"], n) if o.get("pages") else range(n))}
        for i, a in plan.items():
            pdf.pages[i].rotate(a, relative=True)
        dest = work / "out.pdf"
        pdf.save(dest)
    return [Out(dest, f"{stem(f.name)}-rotated.pdf", PDF_MIME)]


def pdf_protect(ins: list[In], o: dict, work: Path) -> list[Out]:
    import pikepdf

    f = ins[0]
    pw = o.get("password") or ""
    if len(pw) < 6:
        raise ToolError("Password must be at least 6 characters.")
    with _open_pdf(f.path) as pdf:
        dest = work / "out.pdf"
        pdf.save(dest, encryption=pikepdf.Encryption(owner=pw, user=pw, R=6))
    return [Out(dest, f"{stem(f.name)}-protected.pdf", PDF_MIME)]


def pdf_unlock(ins: list[In], o: dict, work: Path) -> list[Out]:
    import pikepdf

    f = ins[0]
    try:
        pdf = pikepdf.open(f.path, password=o.get("password") or "")
    except pikepdf.PasswordError:
        raise ToolError("Incorrect password.") from None
    except pikepdf.PdfError:
        raise ToolError("The PDF could not be read.") from None
    with pdf:
        dest = work / "out.pdf"
        pdf.save(dest)
    return [Out(dest, f"{stem(f.name)}-unlocked.pdf", PDF_MIME)]


def _gs_compress(src: Path, dest: Path, level: str, dpi: int | None = None, q: float | None = None) -> bool:
    """One Ghostscript pass. With dpi/q, force every image to that resolution and JPEG QFactor."""
    argv = ["gs", "-dSAFER", "-dNOPAUSE", "-dBATCH", "-dQUIET", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.6",
            f"-dPDFSETTINGS=/{level}", "-dDetectDuplicateImages=true", f"-sOutputFile={dest.name}"]
    if dpi:
        dict_ = f"<< /QFactor {q} /Blend 1 /HSamples [2 1 1 2] /VSamples [2 1 1 2] >>"
        argv += ["-dPassThroughJPEGImages=false", "-dPassThroughJPXImages=false",
                 "-dDownsampleColorImages=true", "-dDownsampleGrayImages=true", "-dDownsampleMonoImages=true",
                 "-dColorImageDownsampleThreshold=1.0", "-dGrayImageDownsampleThreshold=1.0",
                 "-dMonoImageDownsampleThreshold=1.0", "-dColorImageDownsampleType=/Bicubic",
                 "-dGrayImageDownsampleType=/Bicubic", f"-dColorImageResolution={dpi}",
                 f"-dGrayImageResolution={dpi}", f"-dMonoImageResolution={max(dpi * 2, 150)}",
                 "-dAutoFilterColorImages=false", "-dAutoFilterGrayImages=false",
                 "-dColorImageFilter=/DCTEncode", "-dGrayImageFilter=/DCTEncode",
                 "-c", f"<< /ColorImageDict {dict_} /GrayImageDict {dict_} >> setdistillerparams", "-f"]
    argv.append(src.name)
    r = run(argv, cwd=dest.parent, timeout=150, mem_mb=1024)
    return r.returncode == 0 and dest.exists() and dest.stat().st_size > 0


# Image resolution (dpi) and JPEG QFactor, best quality first. Measured on a 300 dpi 10-page
# scan (30 MB): 9.2 MB at the first step, 0.7 MB at 50 dpi; text is never rasterised.
TARGET_LADDER = ((200, 0.4), (150, 0.4), (150, 0.76), (120, 0.76), (100, 0.9), (85, 1.0),
                 (72, 1.3), (60, 1.6), (50, 2.0), (40, 2.5))
TARGET_BUDGET_S = 200  # stop searching and keep the best result after this long (job limit is 300 s)


def _kb(n: int) -> str:
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{max(1, round(n / 1024))} KB"


def _optimise(src: Path, dest: Path) -> None:
    import pikepdf

    with _open_pdf(src) as pdf:
        pdf.save(dest, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)


def _compress_to_target(f: In, target: int, work: Path) -> Result:
    import time

    src = work / "in.pdf"
    shutil.copyfile(f.path, src)
    name = f"{stem(f.name)}-compressed.pdf"
    orig = src.stat().st_size
    best = work / "best.pdf"
    _optimise(src, best)  # also rejects encrypted/damaged PDFs with a clear message
    if best.stat().st_size > orig:
        shutil.copyfile(src, best)
    if best.stat().st_size <= target:
        return Result([Out(best, name, PDF_MIME)], f"Your PDF was already under {_kb(target)}, so images were left untouched.")
    # binary search for the highest-quality step that fits (size falls steadily along the ladder)
    started = time.monotonic()
    lo, hi, fit, smallest = 0, len(TARGET_LADDER) - 1, None, None
    while lo <= hi and time.monotonic() - started < TARGET_BUDGET_S:
        mid = (lo + hi) // 2
        out = work / f"step{mid}.pdf"
        if not _gs_compress(src, out, "ebook", *TARGET_LADDER[mid]):
            raise ToolError("Compression failed. The PDF may be damaged or encrypted.")
        size = out.stat().st_size
        if smallest is None or size < smallest[1]:
            smallest = (out, size)
        if size <= target:
            fit, hi = (out, mid), mid - 1
        else:
            lo = mid + 1
    if fit:
        shutil.move(str(fit[0]), best)
        dpi = TARGET_LADDER[fit[1]][0]
        return Result([Out(best, name, PDF_MIME)], f"Compressed to {_kb(best.stat().st_size)} (target {_kb(target)}); images at about {dpi} dpi.")
    if smallest and smallest[1] < best.stat().st_size:
        shutil.move(str(smallest[0]), best)
    got = best.stat().st_size
    return Result([Out(best, name, PDF_MIME)],
                  f"Couldn't reach {_kb(target)}: the smallest this PDF compresses to while staying readable is {_kb(got)}. "
                  "Most of its size is probably text, fonts or vector graphics, which can't be shrunk further.")


def pdf_compress(ins: list[In], o: dict, work: Path) -> list[Out]:
    f = ins[0]
    level = o.get("level") or "ebook"
    if level == "target":
        kb = o.get("target_kb")
        if not isinstance(kb, int) or kb < 10:
            raise ToolError("Enter a target size of at least 10 KB.")
        return _compress_to_target(f, kb * 1024, work)
    if level not in ("screen", "ebook", "printer"):
        raise ToolError("Invalid compression level.")
    src = work / "in.pdf"
    shutil.copyfile(f.path, src)
    dest = work / "out.pdf"
    if not _gs_compress(src, dest, level):
        raise ToolError("Compression failed. The PDF may be damaged or encrypted.")
    if dest.stat().st_size >= f.path.stat().st_size:
        # do not deliver a larger file; return the original optimised by QPDF instead
        _optimise(f.path, dest)
    return [Out(dest, f"{stem(f.name)}-compressed.pdf", PDF_MIME)]


def pdf_to_images(ins: list[In], o: dict, work: Path) -> list[Out]:
    import fitz

    f = ins[0]
    fmt = "png" if o.get("format") == "png" else "jpeg"
    dpi = int(o.get("dpi") or 150)
    if dpi not in (72, 150, 300):
        raise ToolError("Invalid resolution.")
    doc = fitz.open(f.path)
    if doc.needs_pass:
        raise ToolError("This PDF is password-protected. Unlock it first.")
    if len(doc) > 200:
        raise ToolError("PDF to images supports up to 200 pages.")
    parts = []
    ext = "png" if fmt == "png" else "jpg"
    for i, page in enumerate(doc):
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        if pix.width * pix.height > get_settings().max_image_pixels:
            raise ToolError("Page is too large to render at this resolution.")
        p = work / f"page-{i + 1}.{ext}"
        if fmt == "png":
            pix.save(p)
        else:
            p.write_bytes(pix.tobytes("jpg", jpg_quality=85))
        parts.append((p, f"{stem(f.name)}-page-{i + 1}.{ext}"))
    doc.close()
    if len(parts) == 1:
        p, n = parts[0]
        return [Out(p, n, f"image/{fmt}")]
    return [Out(_zip(parts, work / "images.zip"), f"{stem(f.name)}-images.zip", ZIP_MIME)]


_PAGE_SIZES = {"a4": (595.0, 842.0), "letter": (612.0, 792.0)}


def _is_svg(f: In) -> bool:
    return f.mime == "image/svg+xml" or f.name.lower().endswith(".svg")


def _svg_pdf(f: In):
    """Self-contained SVG (re-checked here) converted to a one-page vector PDF by MuPDF."""
    import fitz

    data = f.path.read_bytes()
    try:
        check_svg(data)
    except ValidationFailed as e:
        raise ToolError(str(e)) from None
    try:
        svg = fitz.open(stream=data, filetype="svg")
        pdf = fitz.open("pdf", svg.convert_to_pdf())
        svg.close()
    except Exception:
        raise ToolError("The SVG could not be read.") from None
    if not len(pdf) or pdf[0].rect.is_empty:
        raise ToolError("The SVG has no size (add width/height or a viewBox).")
    return pdf


def _load_square(f: In, px: int, fit: str):
    """Any supported image (SVG drawn at px) as an RGBA square of px × px."""
    from PIL import Image, ImageOps

    if _is_svg(f):
        pdf = _svg_pdf(f)
        r = pdf[0].rect
        zoom = px / max(r.width, r.height) if fit == "contain" else px / min(r.width, r.height)
        pix = pdf[0].get_pixmap(matrix=fitz_matrix(zoom), alpha=True)
        im = Image.frombytes("RGBA", (pix.width, pix.height), pix.samples)
        pdf.close()
    else:
        im = _img_open(f).convert("RGBA")
    if fit == "cover":
        return ImageOps.fit(im, (px, px), Image.LANCZOS)
    im = ImageOps.contain(im, (px, px), Image.LANCZOS)
    sq = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    sq.paste(im, ((px - im.width) // 2, (px - im.height) // 2))
    return sq


def fitz_matrix(z: float):
    import fitz

    return fitz.Matrix(z, z)


def images_to_pdf(ins: list[In], o: dict, work: Path) -> list[Out]:
    import fitz
    from PIL import Image, ImageOps

    register_image_formats()
    Image.MAX_IMAGE_PIXELS = get_settings().max_image_pixels
    doc = fitz.open()
    size = o.get("page_size") or "fit"
    for k, f in enumerate(ins):
        if _is_svg(f):  # vector: placed as PDF drawing, stays sharp
            vec = _svg_pdf(f)
            r = vec[0].rect
            if size == "fit":
                page = doc.new_page(width=r.width, height=r.height)
                rect = page.rect
            else:
                pw, ph = _PAGE_SIZES[size]
                if r.width > r.height:
                    pw, ph = ph, pw
                page = doc.new_page(width=pw, height=ph)
                rect = fitz.Rect(24, 24, pw - 24, ph - 24)
            page.show_pdf_page(rect, vec, 0)
            vec.close()
            continue
        with Image.open(f.path) as im:
            im = ImageOps.exif_transpose(im)
            im = _flatten(im)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=90)
            w, h = im.size
        if size == "fit":
            pw, ph = w * 72 / 96, h * 72 / 96
            page = doc.new_page(width=pw, height=ph)
            rect = page.rect
        else:
            pw, ph = _PAGE_SIZES[size]
            if w > h:
                pw, ph = ph, pw
            page = doc.new_page(width=pw, height=ph)
            m = 24
            rect = fitz.Rect(m, m, pw - m, ph - m)
        page.insert_image(rect, stream=buf.getvalue(), keep_proportion=True)
    dest = work / "images.pdf"
    doc.save(dest, deflate=True, garbage=3)
    doc.close()
    name = f"{stem(ins[0].name)}.pdf" if len(ins) == 1 else "images.pdf"
    return [Out(dest, name, PDF_MIME)]


# Tesseract language packs installed in the worker image (backend/Dockerfile); a test checks they match.
OCR_LANGUAGES = ("eng", "hin", "ben", "mar", "tel", "tam", "guj", "urd", "kan", "ori", "mal",
                 "chi_sim", "chi_tra", "spa", "ara", "fra", "por", "rus")


def pdf_ocr(ins: list[In], o: dict, work: Path) -> list[Out]:
    import fitz

    f = ins[0]
    src = fitz.open(f.path)
    if src.needs_pass:
        raise ToolError("This PDF is password-protected. Unlock it first.")
    max_pages = int(o.get("_ocr_max_pages") or 30)  # set from the user's plan when the job was created
    if len(src) > max_pages:
        raise ToolError(f"OCR is limited to {max_pages} pages per file on your plan.")
    lang = o.get("language") or "eng"
    if lang not in OCR_LANGUAGES:
        raise ToolError("This OCR language is not installed.")
    langs = f"{lang}+eng" if lang != "eng" and o.get("with_english") else lang
    out = fitz.open()
    for i, page in enumerate(src):
        img = work / f"p{i}.png"
        page.get_pixmap(dpi=300, alpha=False).save(img)
        base = work / f"p{i}"
        r = run(["tesseract", img.name, base.name, "-l", langs, "pdf"], cwd=work, timeout=120, mem_mb=1024)
        pdfp = work / f"p{i}.pdf"
        if r.returncode != 0 or not pdfp.exists():
            raise ToolError("OCR failed on page %d." % (i + 1))
        with fitz.open(pdfp) as pg:
            out.insert_pdf(pg)
        img.unlink(missing_ok=True)
    dest = work / "ocr.pdf"
    out.save(dest, deflate=True, garbage=3)
    out.close()
    src.close()
    return [Out(dest, f"{stem(f.name)}-ocr.pdf", PDF_MIME)]


def pdf_to_docx(ins: list[In], o: dict, work: Path) -> list[Out]:
    import fitz
    from docx import Document
    from docx.shared import Pt

    f = ins[0]
    src = fitz.open(f.path)
    if src.needs_pass:
        raise ToolError("This PDF is password-protected. Unlock it first.")
    doc = Document()
    total_chars = 0
    for pi, page in enumerate(src):
        if pi:
            doc.add_page_break()
        for block in page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            para = doc.add_paragraph()
            for line in block["lines"]:
                for span in line["spans"]:
                    text = span["text"]
                    if not text.strip():
                        continue
                    run_ = para.add_run(text)
                    run_.font.size = Pt(max(6, min(48, round(span["size"]))))
                    run_.bold = bool(span["flags"] & 16)
                    run_.italic = bool(span["flags"] & 2)
                    total_chars += len(text)
                para.add_run(" ")
    src.close()
    if total_chars == 0:
        raise ToolError("No text found. This looks like a scanned PDF: run OCR PDF first.")
    dest = work / "out.docx"
    doc.save(dest)
    return [Out(dest, f"{stem(f.name)}.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")]


def _xl_safe(v):
    """Neutralise spreadsheet formula injection (CSV/XLSX injection)."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def pdf_to_xlsx(ins: list[In], o: dict, work: Path) -> list[Out]:
    import pdfplumber
    from openpyxl import Workbook

    f = ins[0]
    wb = Workbook()
    wb.remove(wb.active)
    found = 0
    try:
        pdf = pdfplumber.open(f.path)
    except Exception:
        raise ToolError("The PDF could not be read (it may be encrypted).") from None
    with pdf:
        if len(pdf.pages) > 100:
            raise ToolError("PDF to Excel supports up to 100 pages.")
        for pi, page in enumerate(pdf.pages, 1):
            tables = page.extract_tables()
            for ti, table in enumerate(tables, 1):
                ws = wb.create_sheet(f"P{pi}-T{ti}"[:31])
                for row in table:
                    ws.append([_xl_safe(c) for c in row])
                found += 1
        if not found:
            ws = wb.create_sheet("Text")
            for page in pdf.pages:
                for line in (page.extract_text() or "").splitlines():
                    ws.append([_xl_safe(line)])
    dest = work / "out.xlsx"
    wb.save(dest)
    return [Out(dest, f"{stem(f.name)}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")]


def pdf_to_pptx(ins: list[In], o: dict, work: Path) -> list[Out]:
    import fitz
    from pptx import Presentation
    from pptx.util import Emu

    f = ins[0]
    src = fitz.open(f.path)
    if src.needs_pass:
        raise ToolError("This PDF is password-protected. Unlock it first.")
    if len(src) > 100:
        raise ToolError("PDF to PowerPoint supports up to 100 pages.")
    prs = Presentation()
    # Slides take the first page's shape, within PowerPoint's limits (1 to 56 inches a side, 914400 EMU an inch)
    first = src[0].rect
    w, h = first.width * 12700, first.height * 12700
    k = min(1.0, 56 * 914400 / max(w, h))  # scale a poster-sized first page down to fit
    sw, sh = max(914400, int(w * k)), max(914400, int(h * k))
    prs.slide_width, prs.slide_height = Emu(sw), Emu(sh)
    blank = prs.slide_layouts[6]
    for i, page in enumerate(src):
        img = work / f"s{i}.png"
        pix = page.get_pixmap(dpi=150, alpha=False)
        pix.save(img)
        # Each page keeps its own proportions and is centred; a page of another shape gets white margins, not stretched
        r = page.rect  # the page's own size (after rotation), not the rounded pixel count
        fit = min(sw / r.width, sh / r.height)
        pw, ph = min(sw, round(r.width * fit)), min(sh, round(r.height * fit))
        slide = prs.slides.add_slide(blank)
        slide.shapes.add_picture(str(img), Emu((sw - pw) // 2), Emu((sh - ph) // 2), width=Emu(pw), height=Emu(ph))
    src.close()
    dest = work / "out.pptx"
    prs.save(dest)
    return [Out(dest, f"{stem(f.name)}.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation")]


# ------------------------------------------------------------------ Office / text
def office_to_pdf(ins: list[In], o: dict, work: Path) -> list[Out]:
    f = ins[0]
    ext = Path(f.name).suffix.lower() or ".bin"
    src = work / f"input{ext}"
    shutil.copyfile(f.path, src)
    profile = work / "lo-profile"  # isolated, throwaway LibreOffice profile per job
    profile.mkdir()
    r = run(["soffice", f"-env:UserInstallation=file://{profile}", "--headless", "--norestore", "--nolockcheck",
             "--nodefault", "--nologo", "--convert-to", "pdf", "--outdir", str(work), src.name],
            cwd=work, timeout=240, mem_mb=None, fsize_mb=500)
    dest = work / "input.pdf"
    if r.returncode != 0 or not dest.exists():
        raise ToolError("Conversion failed. The document may be damaged, encrypted or unsupported.")
    return [Out(dest, f"{stem(f.name)}.pdf", PDF_MIME)]


def _unicode_text_pdf(text: str, work: Path) -> Path:
    """Any script, with joined letters and right-to-left lines: laid out by WeasyPrint with the installed fonts."""
    import html
    import unicodedata

    def rtl(line: str) -> bool:
        return next((b != "L" for b in map(unicodedata.bidirectional, line) if b in ("L", "R", "AL")), False)

    lines = re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", "", text.replace("\f", "\n")).split("\n")
    if len(lines) > 50_000:
        raise ToolError("Text is too long (over 50,000 lines).")
    b = work / "bundle"
    b.mkdir()
    with (b / "index.html").open("w", encoding="utf-8") as out:
        out.write('<!doctype html><meta charset="utf-8"><style>'
                  "body{margin:0;font:10pt/1.4 'Liberation Mono',monospace}"
                  "p{margin:0;min-height:1.4em;white-space:pre-wrap;overflow-wrap:anywhere;orphans:1;widows:1}"
                  ".r{direction:rtl;text-align:right}</style>")
        for line in lines:
            out.write(f"<p{' class=r' if rtl(line) else ''}>{html.escape(line)}</p>\n")
    return _render_html(b, {"margin_mm": 18}, work)[0]


def text_to_pdf(ins: list[In], o: dict, work: Path) -> list[Out]:
    import fitz

    f = ins[0]
    raw = f.path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    text = text.replace("\r\n", "\n").replace("\t", "    ")
    try:
        text.encode("latin-1")
    except UnicodeEncodeError:  # the PDF's built-in font has no such letters (Hindi, Arabic, Chinese, curly quotes, €)
        return [Out(_unicode_text_pdf(text, work), f"{stem(f.name)}.pdf", PDF_MIME)]
    doc = fitz.open()
    w, h, m = 595, 842, 50
    fontsize = 10
    lines_per_page = int((h - 2 * m) / (fontsize * 1.4))
    wrapped: list[str] = []
    for line in text.split("\n"):
        while len(line) > 95:
            wrapped.append(line[:95])
            line = line[95:]
        wrapped.append(line)
    if len(wrapped) > 50_000:
        raise ToolError("Text is too long (over 50,000 lines).")
    for start in range(0, max(len(wrapped), 1), lines_per_page):
        page = doc.new_page(width=w, height=h)
        chunk = "\n".join(wrapped[start:start + lines_per_page])
        page.insert_textbox(fitz.Rect(m, m, w - m, h - m), chunk, fontsize=fontsize, fontname="cour")
    dest = work / "out.pdf"
    doc.save(dest, deflate=True)
    doc.close()
    return [Out(dest, f"{stem(f.name)}.pdf", PDF_MIME)]


# ------------------------------------------------------------------ Images
_FMT = {"jpeg": ("JPEG", "jpg", "image/jpeg"), "png": ("PNG", "png", "image/png"), "webp": ("WEBP", "webp", "image/webp")}
_MIME_TO_FMT = {"image/jpeg": "jpeg", "image/png": "png", "image/webp": "webp"}


def _img_open(f: In):
    from PIL import Image, ImageOps

    register_image_formats()
    Image.MAX_IMAGE_PIXELS = get_settings().max_image_pixels
    im = Image.open(f.path)
    im.load()
    return ImageOps.exif_transpose(im)


def _flatten(im):
    """For formats without transparency: transparent areas become white, as on paper."""
    from PIL import Image

    if im.has_transparency_data:
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    return im if im.mode in ("RGB", "L") else im.convert("RGB")


def _img_save(im, fmt: str, dest_stem: Path, quality: int = 90):
    pil, ext, mime = _FMT[fmt]
    if pil == "JPEG":
        im = _flatten(im)
    elif im.mode == "P" and pil == "WEBP":
        im = im.convert("RGBA")
    dest = dest_stem.with_suffix("." + ext)
    kw = {"quality": quality, "optimize": True} if pil in ("JPEG", "WEBP") else {"optimize": True}
    im.save(dest, pil, **kw)  # metadata (EXIF/GPS) is not copied
    return dest, ext, mime


def _per_image(ins: list[In], work: Path, fn, suffix: str) -> list[Out]:
    results = []
    for i, f in enumerate(ins):
        with _img_open(f) as im:
            dest, ext, mime = fn(im, f, work / f"out{i}")
        results.append((dest, f"{stem(f.name)}{suffix}.{ext}", mime))
    if len(results) == 1:
        return [Out(*results[0])]
    return [Out(_zip([(p, n) for p, n, _ in results], work / "images.zip"), f"images{suffix}.zip", ZIP_MIME)]


def _same_fmt(f: In) -> str:
    return _MIME_TO_FMT.get(f.mime, "png")


def image_resize(ins: list[In], o: dict, work: Path) -> list[Out]:
    from PIL import Image

    def fn(im, f, d):
        w0, h0 = im.size
        pct, w, h = int(o.get("percent") or 0), int(o.get("width") or 0), int(o.get("height") or 0)
        if pct:
            w, h = max(1, w0 * pct // 100), max(1, h0 * pct // 100)
        elif w and h and o.get("keep_ratio", True):
            r = min(w / w0, h / h0)
            w, h = max(1, round(w0 * r)), max(1, round(h0 * r))
        elif w and not h:
            h = max(1, round(h0 * w / w0))
        elif h and not w:
            w = max(1, round(w0 * h / h0))
        elif not (w and h):
            raise ToolError("Enter a width, a height or a percentage.")
        if w * h > get_settings().max_image_pixels:
            raise ToolError("Requested size is too large.")
        return _img_save(im.resize((w, h), Image.LANCZOS), _same_fmt(f), d)

    return _per_image(ins, work, fn, "-resized")


def _fit_bytes(im, pil: str, target: int) -> tuple[bytes, tuple[int, int], int | None]:
    """Encode an image as small as needed to fit `target` bytes: the highest quality that fits first,
    then smaller dimensions only if even quality 20 is too big. Returns (data, size, quality)."""
    import io

    from PIL import Image

    def enc(img, q):
        b = io.BytesIO()
        if pil == "PNG":
            img.save(b, "PNG", optimize=True)
        else:
            img.save(b, pil, quality=q, optimize=True)
        return b.getvalue()

    cur = im.convert("RGBA").quantize(colors=256, method=2) if pil == "PNG" else im
    best = None
    for _ in range(12):
        if pil == "PNG":
            data, q = enc(cur, None), None
            if len(data) <= target:
                return data, cur.size, None
            small = data
        else:
            lo, hi, fit = 20, 95, None
            while lo <= hi:  # highest quality that fits
                mid = (lo + hi) // 2
                data = enc(cur, mid)
                if len(data) <= target:
                    fit, lo = (data, mid), mid + 1
                else:
                    hi = mid - 1
            if fit:
                return fit[0], cur.size, fit[1]
            small = enc(cur, 20)
        best = (small, cur.size, None if pil == "PNG" else 20)
        w, h = cur.size
        if min(w, h) <= 40:
            break
        r = max(0.5, min(0.92, (target / len(small)) ** 0.5 * 0.95))
        cur = cur.resize((max(1, round(w * r)), max(1, round(h * r))), Image.LANCZOS)
    return best


def image_compress(ins: list[In], o: dict, work: Path) -> list[Out]:
    if o.get("mode") == "target":
        return _image_compress_target(ins, o, work)
    q = int(o.get("quality") or 75)

    def fn(im, f, d):
        fmt = _same_fmt(f)
        if fmt == "png":
            # PNG is lossless: quantise to a 256-colour palette for real savings
            im2 = im.convert("RGBA").quantize(colors=256, method=2) if q < 90 else im
            return _img_save(im2, "png", d)
        return _img_save(im, fmt, d, quality=q)

    return _per_image(ins, work, fn, "-compressed")


def _image_compress_target(ins: list[In], o: dict, work: Path) -> list[Out]:
    kb = o.get("target_kb")
    if not isinstance(kb, int) or not 5 <= kb <= 10240:
        raise ToolError("Enter a target size between 5 KB and 10240 KB.")
    target = kb * 1024
    as_jpg = o.get("as_jpg", True)
    shrunk, missed = 0, 0

    def fn(im, f, d):
        nonlocal shrunk, missed
        fmt = "jpeg" if as_jpg else _same_fmt(f)
        pil, ext, mime = _FMT[fmt]
        src = _flatten(im) if pil == "JPEG" else (im.convert("RGBA") if im.mode == "P" and pil == "WEBP" else im)
        data, size, _q = _fit_bytes(src, pil, target)
        if size != im.size:
            shrunk += 1
        if len(data) > target:
            missed += 1
        dest = d.with_suffix("." + ext)
        dest.write_bytes(data)  # re-encoded: camera data such as GPS position is not kept
        return dest, ext, mime

    outs = _per_image(ins, work, fn, f"-{kb}kb")
    n = len(ins)
    each = "It is" if n == 1 else "Both are" if n == 2 else f"All {n} are"
    shrunk_who = ("Both" if n == 2 else f"All {n}") if shrunk == n else f"{shrunk} of them"
    if missed:
        note = (f"{missed} of {n} could not get under {kb} KB even at the smallest sensible size; you get the smallest version."
                if n > 1 else f"This picture could not get under {kb} KB even at the smallest sensible size; you get the smallest version.")
    elif shrunk:
        note = (f"{each} under {kb} KB. " + ("Its width and height were reduced as well" if n == 1
                                              else f"{shrunk_who} had their width and height reduced as well") +
                ", because lowering quality alone wasn't enough. Check the form's required pixel size too.")
    else:
        note = f"{each} under {kb} KB at the highest quality that fits, with the original width and height."
    return Result(outs, note)


def _jpeg_pad(data: bytes, size: int) -> bytes:
    """Make a JPEG at least `size` bytes with comment segments (ignored by every viewer), for forms that
    refuse files under a minimum size. The picture itself is unchanged."""
    out = bytearray(data[:2])  # SOI
    need = size - len(data)
    while need > 0:
        n = min(65533, max(1, need - 4))
        out += b"\xff\xfe" + (n + 2).to_bytes(2, "big") + b" " * n
        need -= n + 4
    return bytes(out + data[2:])


def _ink_box(im, margin: float = 0.06):
    """Bounding box of the ink on a light background (signatures), with a small margin; None if blank."""
    g = _flatten(im).convert("L")
    bw = g.point(lambda v: 255 if v < 170 else 0)
    box = bw.getbbox()
    if not box:
        return None
    l, t, r, b = box
    m = round(max(r - l, b - t) * margin)
    return max(0, l - m), max(0, t - m), min(im.width, r + m), min(im.height, b + m)


def _photo_box(im, o: dict):
    """The crop box the user placed over the photo, kept inside the picture; None when there isn't one."""
    vals = [int(o.get(f"crop_{k}") or 0) for k in ("left", "top", "width", "height")]
    l, t, w, h = vals
    if w <= 0 or h <= 0:
        return None
    l, t = min(l, im.width - 1), min(t, im.height - 1)
    r, b = min(l + w, im.width), min(t + h, im.height)
    return (l, t, r, b) if r - l >= 2 and b - t >= 2 else None


def exam_photo_signature(ins: list[In], o: dict, work: Path) -> list[Out]:
    """A photo or signature at an exact print size (mm at a dpi) and inside a KB range, as exam forms ask."""
    import io

    from PIL import Image

    kind = o.get("kind") or "signature"
    w_mm, h_mm = int(o.get("width_mm") or 0), int(o.get("height_mm") or 0)
    dpi = int(o.get("dpi") or 300)
    lo_kb, hi_kb = int(o.get("min_kb") or 0), int(o.get("max_kb") or 0)
    if not (10 <= w_mm <= 300 and 10 <= h_mm <= 300) or dpi not in (100, 200, 300):
        raise ToolError("Enter a width and height between 10 and 300 mm.")
    if not 5 <= hi_kb <= 5000 or lo_kb >= hi_kb:
        raise ToolError("The smallest file size must be below the largest.")
    W, H = round(w_mm / 25.4 * dpi), round(h_mm / 25.4 * dpi)
    f = ins[0]
    with _img_open(f) as im:
        im = _flatten(im).convert("RGB")
        if kind == "signature" and o.get("trim", True):
            box = _ink_box(im)
            if not box:
                raise ToolError("No signature found: the picture looks blank. Sign with a dark pen on white paper.")
            im = im.crop(box)
        # keep proportions: fit inside the box and fill the rest with white (a signature) or crop to fill (a photo)
        r = W / H
        if kind == "photo":
            box = _photo_box(im, o)
            if box:
                im = im.crop(box)
            cw, ch = im.size
            if cw / ch > r:
                nw = round(ch * r)
                im = im.crop(((cw - nw) // 2, 0, (cw - nw) // 2 + nw, ch))
            else:
                nh = round(cw / r)
                im = im.crop((0, (ch - nh) // 2, cw, (ch - nh) // 2 + nh))
            im = im.resize((W, H), Image.LANCZOS)
        else:
            k = min(W / im.width, H / im.height)
            fitted = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
            im = Image.new("RGB", (W, H), (255, 255, 255))
            im.paste(fitted, ((W - fitted.width) // 2, (H - fitted.height) // 2))
    best = None
    lo, hi = 15, 95
    while lo <= hi:  # highest quality under the limit
        q = (lo + hi) // 2
        b = io.BytesIO()
        im.save(b, "JPEG", quality=q, optimize=True, dpi=(dpi, dpi))
        if b.tell() <= hi_kb * 1024:
            best, lo = b.getvalue(), q + 1
        else:
            hi = q - 1
    if best is None:
        raise ToolError(f"Even at low quality this is over {hi_kb} KB at {dpi} dpi. Try a lower resolution.")
    padded = len(best) < lo_kb * 1024
    if padded:
        best = _jpeg_pad(best, lo_kb * 1024 + 64)
    dest = work / "out.jpg"
    dest.write_bytes(best)
    word = "signature" if kind == "signature" else "photo"
    note = (f"Your {word} is {W}×{H} pixels at {dpi} dpi ({w_mm / 10:g} × {h_mm / 10:g} cm), {len(best) / 1024:.1f} KB JPG."
            + (f" It was below {lo_kb} KB, so empty padding was added to reach the minimum; the picture is unchanged." if padded else ""))
    return Result([Out(dest, f"{stem(f.name)}-{word}-{w_mm // 10 if w_mm % 10 == 0 else w_mm / 10:g}x{h_mm / 10:g}cm.jpg", "image/jpeg")], note)


def image_crop(ins: list[In], o: dict, work: Path) -> list[Out]:
    def fn(im, f, d):
        l, t, w, h = (int(o.get(k) or 0) for k in ("left", "top", "width", "height"))
        if l + w > im.width or t + h > im.height:
            raise ToolError(f"Crop area exceeds the image ({im.width}×{im.height}).")
        return _img_save(im.crop((l, t, l + w, t + h)), _same_fmt(f), d)

    return _per_image(ins, work, fn, "-cropped")


def image_rotate(ins: list[In], o: dict, work: Path) -> list[Out]:
    from PIL import Image

    a = o.get("angle") or "90"

    def fn(im, f, d):
        if a == "flip_h":
            r = im.transpose(Image.FLIP_LEFT_RIGHT)
        elif a == "flip_v":
            r = im.transpose(Image.FLIP_TOP_BOTTOM)
        else:
            r = im.rotate(-int(a), expand=True)
        return _img_save(r, _same_fmt(f), d)

    return _per_image(ins, work, fn, "-rotated")


def image_convert(ins: list[In], o: dict, work: Path) -> list[Out]:
    fmt = o.get("format") or "png"
    if fmt not in _FMT:
        raise ToolError("Unsupported output format.")
    return _per_image(ins, work, lambda im, f, d: _img_save(im, fmt, d), "")


# ------------------------------------------------------------------ Icons
ICO_SIZES = {"all": (16, 24, 32, 48, 64, 128, 256), "small": (16, 32, 48), "large": (256,)}


def _ico(f: In, sizes: tuple[int, ...], fit: str, dest: Path) -> Path:
    big = _load_square(f, 256, fit)
    big.save(dest, "ICO", sizes=[(s, s) for s in sizes])
    return dest


def ico_generate(ins: list[In], o: dict, work: Path) -> list[Out]:
    sizes = ICO_SIZES.get(o.get("sizes") or "all")
    if not sizes:
        raise ToolError("Invalid icon sizes.")
    f = ins[0]
    return [Out(_ico(f, sizes, o.get("fit") or "contain", work / "icon.ico"), f"{stem(f.name)}.ico", "image/x-icon")]


_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def favicon_generate(ins: list[In], o: dict, work: Path) -> list[Out]:
    import json

    from PIL import Image

    f, fit = ins[0], o.get("fit") or "contain"
    bg = (o.get("background") or "#ffffff").strip()
    if not _HEX.match(bg):
        raise ToolError("Background must be a hex colour like #ffffff.")
    name = re.sub(r"[\x00-\x1f<>\"\\]", "", (o.get("app_name") or "").strip())[:60]
    d = work / "favicon"
    d.mkdir()
    big = _load_square(f, 512, fit)
    files = [(_ico(f, (16, 32, 48), fit, d / "favicon.ico"), "favicon.ico")]
    for px, fn in ((16, "favicon-16x16.png"), (32, "favicon-32x32.png"), (192, "android-chrome-192x192.png"), (512, "android-chrome-512x512.png")):
        big.resize((px, px), Image.LANCZOS).save(d / fn, "PNG", optimize=True)
        files.append((d / fn, fn))
    apple = Image.new("RGBA", (180, 180), bg)
    apple.alpha_composite(big.resize((180, 180), Image.LANCZOS))
    apple.convert("RGB").save(d / "apple-touch-icon.png", "PNG", optimize=True)
    files.append((d / "apple-touch-icon.png", "apple-touch-icon.png"))
    manifest = {"name": name, "short_name": name, "icons": [
        {"src": "/android-chrome-192x192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "/android-chrome-512x512.png", "sizes": "512x512", "type": "image/png"}],
        "theme_color": bg, "background_color": bg, "display": "standalone"}
    (d / "site.webmanifest").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    files.append((d / "site.webmanifest", "site.webmanifest"))
    (d / "head-tags.html").write_text(
        "<!-- Upload the other files to the root of your website, then paste these lines inside <head>. -->\n"
        '<link rel="icon" href="/favicon.ico" sizes="48x48">\n'
        '<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">\n'
        '<link rel="icon" type="image/png" sizes="16x16" href="/favicon-16x16.png">\n'
        '<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">\n'
        '<link rel="manifest" href="/site.webmanifest">\n', encoding="utf-8")
    files.append((d / "head-tags.html", "head-tags.html"))
    return [Out(_zip(files, work / "favicon.zip"), "favicon.zip", ZIP_MIME)]


# ------------------------------------------------------------------ HTML and web pages to PDF
_PAPER_MM = {"a4": (210, 297), "a3": (297, 420), "a5": (148, 210), "letter": (215.9, 279.4),
             "legal": (215.9, 355.6), "tabloid": (279.4, 431.8)}


def _render_html(bundle: Path, o: dict, work: Path) -> tuple[Path, str]:
    """WeasyPrint in a sandboxed child process (html_child): no network, bundle files only."""
    import json
    import sys

    import app

    size = o.get("page_size") or "a4"
    if size not in _PAPER_MM:
        raise ToolError("Invalid page size.")
    orient = "landscape" if o.get("orientation") == "landscape" else "portrait"
    margin = int(o.get("margin_mm") or 0)
    if not 0 <= margin <= 50:
        raise ToolError("Invalid margin.")
    w, h = _PAPER_MM[size]
    css = f"@page {{ size: {w}mm {h}mm{' landscape' if orient == 'landscape' else ''}; margin: {margin}mm }}"
    dest, meta = work / "page.pdf", work / "meta.json"
    r = run([sys.executable, "-P", "-m", "app.worker.html_child", str(bundle), dest.name, meta.name, css],
            cwd=work, timeout=150, mem_mb=1536, fsize_mb=200,
            env_extra={"PYTHONPATH": str(Path(app.__file__).resolve().parent.parent)})
    if r.returncode == 2:
        raise ToolError((r.stderr.decode(errors="replace").strip().splitlines() or ["The page could not be converted."])[-1][:300])
    if r.returncode != 0 or not dest.exists():
        raise ToolError("The page could not be converted within this server's limits.")
    title = json.loads(meta.read_text(encoding="utf-8")).get("title") or "" if meta.exists() else ""
    return dest, title


def html_to_pdf(ins: list[In], o: dict, work: Path) -> list[Out]:
    f = ins[0]
    b = work / "bundle"
    b.mkdir()
    shutil.copyfile(f.path, b / "index.html")
    dest, _ = _render_html(b, o, work)
    return [Out(dest, f"{stem(f.name)}.pdf", PDF_MIME)]


def web_to_pdf(ins: list[In], o: dict, work: Path) -> list[Out]:
    """Input: the bundle the API fetched (services/webfetch.py) as a ZIP: index.html, manifest.json, res/*."""
    import json

    from app.security import sanitize_filename

    b = work / "bundle"
    b.mkdir()
    with zipfile.ZipFile(ins[0].path) as z:
        names = set(z.namelist())
        if "index.html" not in names or "manifest.json" not in names:
            raise ToolError("The downloaded page is incomplete.")
        for n in names:  # written by our own API; names are still checked
            if n in ("index.html", "manifest.json") or re.fullmatch(r"res/\d{1,4}", n):
                dest = b / n
                dest.parent.mkdir(exist_ok=True)
                with z.open(n) as s, dest.open("wb") as d:
                    shutil.copyfileobj(s, d)
    pdf, title = _render_html(b, o, work)
    host = json.loads((b / "manifest.json").read_text(encoding="utf-8")).get("host") or "page"
    name = sanitize_filename((title or host)[:80]) or "page"
    return [Out(pdf, f"{name}.pdf" if not name.lower().endswith(".pdf") else name, PDF_MIME)]


# ------------------------------------------------------------------ PDF page size
_PT_PER_MM = 72 / 25.4


def pdf_resize(ins: list[In], o: dict, work: Path) -> list[Out]:
    import fitz

    f = ins[0]
    size = o.get("size") or "a4"
    if size == "custom":
        w_mm, h_mm = int(o.get("width_mm") or 0), int(o.get("height_mm") or 0)
        if not (20 <= w_mm <= 2000 and 20 <= h_mm <= 2000):
            raise ToolError("Custom sizes must be 20 to 2000 mm.")
    elif size in _PAPER_MM:
        w_mm, h_mm = _PAPER_MM[size]
    else:
        raise ToolError("Invalid page size.")
    mode = o.get("mode") or "fit"
    orient = o.get("orientation") or "auto"
    if mode not in ("fit", "shrink", "actual") or orient not in ("auto", "portrait", "landscape"):
        raise ToolError("Invalid option.")
    margin = int(o.get("margin_mm") or 0) * _PT_PER_MM
    W, H = w_mm * _PT_PER_MM, h_mm * _PT_PER_MM
    src = fitz.open(f.path)
    if src.needs_pass:
        raise ToolError("This PDF is password-protected. Unlock it first.")
    out = fitz.open()
    cropped = 0
    for pno in range(len(src)):
        r = src[pno].rect  # as displayed (rotation applied)
        short, long_ = sorted((W, H))
        landscape = r.width > r.height if orient == "auto" else orient == "landscape"
        pw, ph = (long_, short) if landscape else (short, long_)
        page = out.new_page(width=pw, height=ph)
        box = fitz.Rect(margin, margin, pw - margin, ph - margin)
        if box.is_empty:
            raise ToolError("The margin is too large for this page size.")
        if mode == "fit":
            target = box  # scaled up or down, proportions kept, centred
        else:
            scale = 1.0 if mode == "actual" else min(1.0, box.width / r.width, box.height / r.height)
            w, h = r.width * scale, r.height * scale
            cx, cy = pw / 2, ph / 2
            target = fitz.Rect(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
            if w > box.width + 0.5 or h > box.height + 0.5:
                cropped += 1
        page.show_pdf_page(target, src, pno)
    dest = work / "resized.pdf"
    out.save(dest, deflate=True, garbage=3)
    n = len(out)
    out.close()
    src.close()
    label = dict(PAPER_LABELS).get(size, f"{w_mm} × {h_mm} mm")
    note = f"{n} page{'s' if n != 1 else ''} now {label}."
    if cropped:
        note += f" {cropped} page{'s were' if cropped != 1 else ' was'} larger than the new size and cropped at the edges; choose \"Scale to fit\" to keep everything."
    return Result([Out(dest, f"{stem(f.name)}-{size}.pdf", PDF_MIME)], note)


# ------------------------------------------------------------------ Watermark, page numbers, text
_NOTO = "/usr/share/fonts/truetype/noto"
# Latin first, then Indian and other scripts: MuPDF shapes each run with HarfBuzz and falls back in order.
_FONT_FILES = ("NotoSans-Bold.ttf", "NotoSansDevanagari-Bold.ttf", "NotoSansBengali-Bold.ttf", "NotoSansGujarati-Bold.ttf",
               "NotoSansGurmukhi-Bold.ttf", "NotoSansTamil-Bold.ttf", "NotoSansTelugu-Bold.ttf", "NotoSansKannada-Bold.ttf",
               "NotoSansMalayalam-Bold.ttf", "NotoSansOriya-Bold.ttf", "NotoNaskhArabic-Bold.ttf", "NotoSansHebrew-Bold.ttf")
_COLOURS = {"grey": "#808080", "red": "#c00000", "blue": "#1f4fbf", "green": "#1e7b34", "black": "#000000"}


def _font_css(size: float, colour: str, extra: str = "", weight: str = "Bold") -> str:
    import os

    faces, fams = [], []
    for i, fn in enumerate(f.replace("-Bold.", f"-{weight}.") for f in _FONT_FILES):
        if os.path.exists(f"{_NOTO}/{fn}"):
            faces.append(f"@font-face{{font-family:kc{i};src:url({fn})}}")
            fams.append(f"kc{i}")
    fams.append("sans-serif")
    return "".join(faces) + f"body{{margin:0}} p{{font-family:{','.join(fams)};font-size:{size}px;color:{colour};margin:0;white-space:nowrap;{extra}}}"


def _subset_fonts(doc) -> None:
    """Embed only the glyphs used. Full Noto fonts add hundreds of KB per file.
    Skipped for fill-in forms, whose fields may need the full font later."""
    if doc.is_form_pdf:
        return
    try:
        doc.subset_fonts()
    except Exception:  # noqa: BLE001  a bigger file is better than a failed job
        log.warning("font subsetting failed", exc_info=True)


def _text_stamp(text: str, colour: str, opacity: float):
    """A one-page PDF holding the shaped text; returns (doc, clip rect)."""
    import html as h

    import fitz

    wm = fitz.open()
    page = wm.new_page(width=4000, height=300)
    page.insert_htmlbox(page.rect, f"<p>{h.escape(text)}</p>", css=_font_css(100, colour, "text-align:left"),
                        archive=fitz.Archive(_NOTO), opacity=opacity)
    bb = fitz.Rect()
    for item in page.get_bboxlog():
        bb |= fitz.Rect(item[1])
    bb &= page.rect
    if bb.is_empty or bb.width < 1:
        raise ToolError("The watermark text could not be drawn.")
    _subset_fonts(wm)
    return wm, bb + (-4, -4, 4, 4) & page.rect


def _image_stamp(f: In, opacity: float):
    import io

    import fitz
    from PIL import Image

    register_image_formats()
    im = _img_open(f) if not _is_svg(f) else _load_square(f, 1000, "contain")
    im = im.convert("RGBA")
    if max(im.size) > 2000:
        im.thumbnail((2000, 2000))
    alpha = im.getchannel("A").point(lambda a: int(a * opacity))
    im.putalpha(alpha)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    wm = fitz.open()
    page = wm.new_page(width=im.width, height=im.height)
    page.insert_image(page.rect, stream=buf.getvalue())
    return wm, page.rect


def _rotated_box(w: float, h: float, deg: float) -> tuple[float, float]:
    import math

    a = math.radians(deg)
    return abs(w * math.cos(a)) + abs(h * math.sin(a)), abs(w * math.sin(a)) + abs(h * math.cos(a))


def pdf_watermark(ins: list[In], o: dict, work: Path) -> list[Out]:
    import fitz

    pdfs = [f for f in ins if f.mime == PDF_MIME]
    imgs = [f for f in ins if f.mime != PDF_MIME]
    if len(pdfs) != 1:
        raise ToolError("Add exactly one PDF (and, for a logo watermark, one image).")
    f = pdfs[0]
    kind = o.get("kind") or "text"
    opacity = max(5, min(100, int(o.get("opacity") or 30))) / 100
    if kind == "image":
        if len(imgs) != 1:
            raise ToolError("For an image watermark, add one image (PNG with transparency works best) along with the PDF.")
        wm, clip = _image_stamp(imgs[0], opacity)
    elif kind == "text":
        text = " ".join(str(o.get("text") or "").split())[:100]
        if not text:
            raise ToolError("Enter the watermark text.")
        colour = _COLOURS.get(o.get("colour") or "grey")
        if not colour:
            raise ToolError("Invalid colour.")
        wm, clip = _text_stamp(text, colour, opacity)
    else:
        raise ToolError("Invalid watermark type.")
    position = o.get("position") or "diagonal"
    frac = {"small": 0.3, "medium": 0.55, "large": 0.85}.get(o.get("size") or "medium")
    if position not in ("diagonal", "center", "top", "bottom", "tiled") or not frac:
        raise ToolError("Invalid option.")
    doc = fitz.open(f.path)
    if doc.needs_pass:
        raise ToolError("This PDF is password-protected. Unlock it first.")
    targets = set(_pages(o["pages"], len(doc))) if o.get("pages") else set(range(len(doc)))
    overlay = (o.get("layer") or "over") == "over"
    w, h = clip.width, clip.height
    for pno in sorted(targets):
        page = doc[pno]
        if page.rotation:
            page.remove_rotation()  # same look; coordinates below are then what you see
        W, H = page.rect.width, page.rect.height
        deg = 45 if position in ("diagonal", "tiled") else 0
        bw, bh = _rotated_box(w, h, deg)
        if position == "tiled":
            s = 0.3 * W / bw
            sx, sy = bw * s, bh * s
            nx, ny = max(1, int(W / (sx * 1.15)) + 1), max(1, int(H / (sy * 1.3)) + 1)
            if nx * ny > 80:
                raise ToolError("The watermark is too small to tile on this page.")
            gx, gy = W / nx, H / ny
            for i in range(nx):
                for j in range(ny):
                    cx, cy = gx * (i + 0.5), gy * (j + 0.5)
                    page.show_pdf_page(fitz.Rect(cx - sx / 2, cy - sy / 2, cx + sx / 2, cy + sy / 2), wm, 0,
                                       clip=clip, rotate=deg, overlay=overlay)
            continue
        s = min(frac * W / bw, 0.9 * H / bh) if deg else min(frac * W / w, 0.4 * H / h)
        sx, sy = bw * s, bh * s
        margin = 0.06 * min(W, H)
        cx = W / 2
        cy = {"top": margin + sy / 2, "bottom": H - margin - sy / 2}.get(position, H / 2)
        page.show_pdf_page(fitz.Rect(cx - sx / 2, cy - sy / 2, cx + sx / 2, cy + sy / 2), wm, 0,
                           clip=clip, rotate=deg, overlay=overlay)
    dest = work / "watermarked.pdf"
    doc.save(dest, garbage=3, deflate=True)
    return [Out(dest, f"{stem(f.name)}-watermarked.pdf", PDF_MIME)]


_NUMBER_FORMATS = {"n": "{n}", "page_n": "Page {n}", "page_n_of": "Page {n} of {total}", "n_of": "{n} / {total}", "dash": "- {n} -"}


def pdf_page_numbers(ins: list[In], o: dict, work: Path) -> list[Out]:
    import fitz

    f = ins[0]
    fmt = _NUMBER_FORMATS.get(o.get("format") or "n")
    position = o.get("position") or "bottom-center"
    vpos, _, hpos = position.partition("-")
    if not fmt or vpos not in ("top", "bottom") or hpos not in ("left", "center", "right"):
        raise ToolError("Invalid option.")
    start = int(o.get("start_at") or 1)
    size = int(o.get("font_size") or 11)
    margin = int(o.get("margin_mm") or 12) * _PT_PER_MM
    if not (0 <= start <= 100000 and 6 <= size <= 48):
        raise ToolError("Invalid option.")
    doc = fitz.open(f.path)
    if doc.needs_pass:
        raise ToolError("This PDF is password-protected. Unlock it first.")
    first = 1 if o.get("skip_first") else 0
    numbered = list(range(first, len(doc)))
    total = start + len(numbered) - 1
    css = _font_css(size, "#000000", f"text-align:{hpos}", weight="Regular")
    arch = fitz.Archive(_NOTO)
    for k, pno in enumerate(numbered):
        page = doc[pno]
        if page.rotation:
            page.remove_rotation()
        W, H = page.rect.width, page.rect.height
        box_h = size * 1.8
        y0 = margin if vpos == "top" else H - margin - box_h
        rect = fitz.Rect(margin, y0, W - margin, y0 + box_h)
        if rect.is_empty:
            raise ToolError("The margin is too large for this page.")
        label = fmt.format(n=start + k, total=total)
        page.insert_htmlbox(rect, f"<p>{label}</p>", css=css, archive=arch)
    _subset_fonts(doc)
    dest = work / "numbered.pdf"
    doc.save(dest, garbage=3, deflate=True)
    return Result([Out(dest, f"{stem(f.name)}-numbered.pdf", PDF_MIME)],
                  f"Numbered {len(numbered)} page{'s' if len(numbered) != 1 else ''} ({start} to {total}).")


def pdf_to_text(ins: list[In], o: dict, work: Path) -> list[Out]:
    import fitz

    f = ins[0]
    doc = fitz.open(f.path)
    if doc.needs_pass:
        raise ToolError("This PDF is password-protected. Unlock it first.")
    pages = _pages(o["pages"], len(doc)) if o.get("pages") else list(range(len(doc)))
    separators = bool(o.get("page_breaks", True))
    dest = work / "text.txt"
    chars = 0
    with dest.open("w", encoding="utf-8", newline="\n") as out:
        for i, pno in enumerate(pages):
            text = doc[pno].get_text("text", sort=True).replace("\r", "")
            chars += len(text.strip())
            if separators:
                out.write(f"{'' if i == 0 else chr(10)}===== Page {pno + 1} =====\n")
            out.write(text.rstrip() + "\n")
    if chars == 0:
        raise ToolError("No text found: this PDF looks scanned (pages are pictures). Use OCR PDF first, then try again.")
    note = f"{len(pages)} page{'s' if len(pages) != 1 else ''}, {chars:,} characters."
    scanned = sum(1 for pno in pages if not doc[pno].get_text("text").strip())
    if scanned:
        note += f" {scanned} page{'s have' if scanned != 1 else ' has'} no text (probably scanned); OCR PDF can read those."
    return Result([Out(dest, f"{stem(f.name)}.txt", "text/plain")], note)


PAPER_LABELS = (("a4", "A4"), ("a3", "A3"), ("a5", "A5"), ("letter", "Letter"), ("legal", "Legal"), ("tabloid", "Tabloid"))


# ------------------------------------------------------------------ Archives
def zip_create(ins: list[In], o: dict, work: Path) -> list[Out]:
    return [Out(_zip([(f.path, f.name) for f in ins], work / "archive.zip"), "archive.zip", ZIP_MIME)]


# Extracted files get a real type only for formats the site can preview; everything else is
# a generic download (always served as an attachment with nosniff).
_PREVIEW_MIME = {".pdf": PDF_MIME, ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
                 ".webp": "image/webp", ".gif": "image/gif", ".txt": "text/plain", ".csv": "text/csv"}


def _extracted(path: Path, arc_name: str) -> Out:
    from app.security import sanitize_filename

    name = sanitize_filename(arc_name.replace("\\", "/").replace("/", "_"))
    return Out(path, name, _PREVIEW_MIME.get(Path(name).suffix.lower(), "application/octet-stream"))


def archive_extract(ins: list[In], o: dict, work: Path) -> list[Out]:
    """7z and RAR, unpacked by libarchive in a sandboxed child process (see archive_child)."""
    import json
    import sys

    import app

    f = ins[0]
    src, out, manifest = work / "in.archive", work / "x", work / "manifest.json"
    shutil.copyfile(f.path, src)
    out.mkdir()
    r = run([sys.executable, "-P", "-m", "app.worker.archive_child", src.name, out.name, manifest.name,
             str(ZIP_MAX_ENTRIES), str(ZIP_MAX_TOTAL)],
            cwd=work, timeout=120, mem_mb=768, fsize_mb=ZIP_MAX_TOTAL // 1048576,
            env_extra={"PYTHONPATH": str(Path(app.__file__).resolve().parent.parent)})
    if r.returncode == 2:
        raise ToolError((r.stderr.decode(errors="replace").strip().splitlines() or ["The archive could not be read."])[-1][:300])
    if r.returncode != 0 or not manifest.exists():
        raise ToolError("The archive could not be unpacked within this server's limits.")
    result = json.loads(manifest.read_text(encoding="utf-8"))
    outs = [_extracted(out / e["file"], e["name"]) for e in result["files"]]
    if not outs:
        raise ToolError("The archive is empty." + (" It only contains links, which are not extracted." if result["skipped"] else ""))
    n = result["skipped"]
    return Result(outs, f"{n} link{'s' if n != 1 else ''} in the archive {'were' if n != 1 else 'was'} skipped: only regular files are extracted." if n else None)


def zip_extract(ins: list[In], o: dict, work: Path) -> list[Out]:
    f = ins[0]
    check_zip_limits(f.path)
    outs: list[Out] = []
    total = 0
    with zipfile.ZipFile(f.path) as z:
        files = [i for i in z.infolist() if not i.is_dir()]
        if len(files) > ZIP_MAX_ENTRIES:
            raise ToolError(f"Archive has more than {ZIP_MAX_ENTRIES} files.")
        for k, info in enumerate(files):
            dest = work / f"x{k}"
            # stream with an actual-bytes cap: never trust header sizes
            with z.open(info) as src, dest.open("wb") as out:
                while chunk := src.read(1024 * 1024):
                    total += len(chunk)
                    if total > ZIP_MAX_TOTAL:
                        raise ToolError("Archive expands to more than 200 MB.")
                    out.write(chunk)
            outs.append(_extracted(dest, info.filename))
    if not outs:
        raise ToolError("The archive is empty.")
    return outs


# ------------------------------------------------------------------ Stamp
STAMPS = {"approved": ("APPROVED", "green"), "paid": ("PAID", "green"), "received": ("RECEIVED", "blue"),
          "draft": ("DRAFT", "grey"), "confidential": ("CONFIDENTIAL", "red"), "copy": ("COPY", "blue"),
          "original": ("ORIGINAL", "blue"), "rejected": ("REJECTED", "red"), "void": ("VOID", "red"),
          "urgent": ("URGENT", "red"), "custom": ("", "red")}
_STAMP_SPOTS = ("top-right", "top-left", "top-center", "center", "bottom-left", "bottom-center", "bottom-right")


def _today_ist() -> str:
    from datetime import datetime, timedelta, timezone

    return datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %Y")


def _stamp_doc(text: str, date: str, colour: str, opacity: float):
    """A one-page PDF with a rubber-stamp: the text in a double rounded frame, an optional date below."""
    import html as h

    import fitz

    def measure(t: str, size: int):
        tmp = fitz.open()
        pg = tmp.new_page(width=4000, height=size * 3)
        pg.insert_htmlbox(pg.rect, f"<p>{h.escape(t)}</p>", css=_font_css(size, colour, "text-align:left"), archive=fitz.Archive(_NOTO))
        bb = fitz.Rect()
        for item in pg.get_bboxlog():
            bb |= fitz.Rect(item[1])
        return bb & pg.rect

    big = measure(text, 100)
    if big.is_empty or big.width < 1:
        raise ToolError("The stamp text could not be drawn.")
    small = measure(date, 42) if date else fitz.Rect()
    pad, gap = 34, 10
    w = max(big.width, small.width) + 2 * pad
    hgt = big.height + (small.height + gap if date else 0) + 2 * pad
    doc = fitz.open()
    page = doc.new_page(width=w, height=hgt)
    rgb = tuple(int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    page.draw_rect(fitz.Rect(4, 4, w - 4, hgt - 4), color=rgb, width=7, radius=0.12, stroke_opacity=opacity)
    page.draw_rect(fitz.Rect(16, 16, w - 16, hgt - 16), color=rgb, width=2.5, radius=0.1, stroke_opacity=opacity)
    y = pad - big.y0
    page.insert_htmlbox(fitz.Rect(0, y, w, y + big.y1 + 2), f"<p>{h.escape(text)}</p>",
                        css=_font_css(100, colour, "text-align:center"), archive=fitz.Archive(_NOTO), opacity=opacity)
    if date:
        y2 = pad + big.height + gap - small.y0
        page.insert_htmlbox(fitz.Rect(0, y2, w, y2 + small.y1 + 2), f"<p>{h.escape(date)}</p>",
                            css=_font_css(42, colour, "text-align:center"), archive=fitz.Archive(_NOTO), opacity=opacity)
    _subset_fonts(doc)
    return doc


def pdf_stamp(ins: list[In], o: dict, work: Path) -> list[Out]:
    import fitz

    f = ins[0]
    kind = o.get("stamp") or "approved"
    if kind not in STAMPS:
        raise ToolError("Choose a stamp.")
    text, auto = STAMPS[kind]
    if kind == "custom":
        text = " ".join(str(o.get("text") or "").split())[:40]
        if not text:
            raise ToolError("Type the text for your stamp.")
    colour = _COLOURS.get(auto if (o.get("colour") or "auto") == "auto" else o.get("colour"))
    if not colour:
        raise ToolError("Invalid colour.")
    when = o.get("date") or "none"
    date = {"none": "", "today": _today_ist()}.get(when)
    if when == "custom":
        date = " ".join(str(o.get("date_text") or "").split())[:40]
    if date is None:
        raise ToolError("Invalid date option.")
    spot = o.get("position") or "top-right"
    frac = {"small": 0.22, "medium": 0.32, "large": 0.48}.get(o.get("size") or "medium")
    if spot not in _STAMP_SPOTS or not frac:
        raise ToolError("Invalid option.")
    opacity = max(20, min(100, int(o.get("opacity") or 85))) / 100
    deg = 10 if o.get("tilt", True) else 0  # turned a little anticlockwise, like a hand-pressed stamp
    stamp = _stamp_doc(text, date, colour, opacity)
    sw, sh = stamp[0].rect.width, stamp[0].rect.height
    bw, bh = _rotated_box(sw, sh, deg)
    doc = fitz.open(f.path)
    if doc.needs_pass:
        raise ToolError("This PDF is password-protected. Unlock it first.")
    n = len(doc)
    which = o.get("which") or "first"
    targets = {"first": [0], "last": [n - 1], "all": list(range(n))}.get(which)
    if which == "custom":
        if not o.get("pages"):
            raise ToolError("Enter the pages to stamp.")
        targets = _pages(o["pages"], n)
    if targets is None:
        raise ToolError("Invalid page choice.")
    for pno in sorted(set(targets)):
        page = doc[pno]
        if page.rotation:
            page.remove_rotation()
        W, H = page.rect.width, page.rect.height
        s = min(frac * W / bw, 0.3 * H / bh)
        rw, rh = bw * s, bh * s
        m = 0.05 * min(W, H)
        v, _, hz = spot.partition("-") if spot != "center" else ("center", "", "center")
        cx = {"left": m + rw / 2, "right": W - m - rw / 2}.get(hz, W / 2)
        cy = {"top": m + rh / 2, "bottom": H - m - rh / 2}.get(v, H / 2)
        # show_pdf_page turns the content inside the rectangle; size it so the turned stamp fits
        page.show_pdf_page(fitz.Rect(cx - rw / 2, cy - rh / 2, cx + rw / 2, cy + rh / 2), stamp, 0, rotate=deg)
    dest = work / "stamped.pdf"
    doc.save(dest, garbage=3, deflate=True)
    pages = len(set(targets))
    return Result([Out(dest, f"{stem(f.name)}-stamped.pdf", PDF_MIME)], f"Stamped {pages} page{'s' if pages != 1 else ''}.")


# ------------------------------------------------------------------ Redact
_EMAIL = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
_PHONE = r"(?<![\w+])\+?\(?\d[\d\s()-]{7,18}\d(?![\w])"
_PAN = r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"
_AADHAAR = r"\b[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}\b"
_CARD = r"\b(?:\d[ -]?){13,19}\b"
_VERHOEFF_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
               [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
               [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
               [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_VERHOEFF_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
               [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
               [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def verhoeff_ok(digits: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][int(ch)]]
    return c == 0


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def _phone_like(m: str) -> bool:
    """10-digit mobile (6-9…), 0 + 10 digits (landline with its code), or + and 10-13 digits."""
    d = "".join(c for c in m if c.isdigit())
    if m.lstrip().startswith("+"):
        return 10 <= len(d) <= 13
    return (len(d) == 10 and d[0] in "6789") or (len(d) == 11 and d[0] == "0")


def redaction_terms(text: str, o: dict) -> set[str]:
    """The exact strings on a page to black out: the user's words (any case) and the chosen patterns."""
    import re

    found: set[str] = set()
    for w in (x.strip() for x in str(o.get("words") or "").replace("\n", ",").split(",")):
        if len(w) >= 2:
            found |= {m.group(0) for m in re.finditer(re.escape(w), text, re.I)}
    if o.get("emails"):
        found |= set(re.findall(_EMAIL, text))
    if o.get("phones"):
        found |= {m.strip() for m in re.findall(_PHONE, text) if _phone_like(m)}
    if o.get("ids"):
        found |= set(re.findall(_PAN, text))
        found |= {m for m in re.findall(_AADHAAR, text) if verhoeff_ok(re.sub(r"\D", "", m))}
        found |= {m.strip() for m in re.findall(_CARD, text) if 13 <= len(re.sub(r"\D", "", m)) <= 19 and luhn_ok(re.sub(r"\D", "", m))}
    return {t for t in found if t.strip()}


def _areas(raw: str, n: int) -> dict[int, list[tuple[float, float, float, float]]]:
    """Boxes drawn on the previews: [{"page": 1, "x": .., "y": .., "w": .., "h": ..}], as fractions of the page."""
    import json

    if not raw:
        return {}
    try:
        items = json.loads(raw)
        if not isinstance(items, list) or len(items) > 500:
            raise ValueError
        out: dict[int, list] = {}
        for a in items:
            p = int(a["page"])
            x, y, w, h = (float(a[k]) for k in ("x", "y", "w", "h"))
            if not 1 <= p <= n or not (0 <= x <= 1 and 0 <= y <= 1 and 0 < w <= 1 and 0 < h <= 1):
                raise ValueError
            out.setdefault(p - 1, []).append((x, y, min(1, x + w), min(1, y + h)))
        return out
    except (ValueError, KeyError, TypeError):
        raise ToolError("The boxes drawn on the pages could not be read. Draw them again.") from None


def pdf_redact(ins: list[In], o: dict, work: Path) -> list[Out]:
    import fitz

    f = ins[0]
    doc = fitz.open(f.path)
    if doc.needs_pass:
        raise ToolError("This PDF is password-protected. Unlock it first.")
    boxes = _areas(o.get("areas") or "", len(doc))
    wants_text = bool(str(o.get("words") or "").strip() or o.get("emails") or o.get("phones") or o.get("ids"))
    if not boxes and not wants_text:
        raise ToolError("Draw boxes on the pages, or enter words or choose what to find.")
    count, pages_hit, no_text = 0, set(), []
    for pno, page in enumerate(doc):
        rects = []
        if page.rotation:
            page.remove_rotation()  # same look; boxes (drawn on what you see) and found words then share coordinates
        W, H = page.rect.width, page.rect.height
        for x0, y0, x1, y1 in boxes.get(pno, []):
            rects.append(fitz.Rect(x0 * W, y0 * H, x1 * W, y1 * H))
        if wants_text:
            text = page.get_text()
            if not text.strip():
                no_text.append(pno + 1)
            for term in redaction_terms(text, o):
                rects += page.search_for(term)
        for r in rects:
            page.add_redact_annot(r, fill=(0, 0, 0))
        if rects:
            # removes the text, vector drawings and image pixels under each box, not just covers them
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS, graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)
            count += len(rects)
            pages_hit.add(pno)
    if not count:
        hint = " Some pages are scans without text: run OCR PDF first, or draw boxes." if no_text else ""
        raise ToolError("Nothing matched, so nothing was redacted." + hint)
    doc.set_metadata({})
    doc.del_xml_metadata()
    for name in doc.embfile_names():
        doc.embfile_del(name)
    dest = work / "redacted.pdf"
    doc.save(dest, garbage=4, deflate=True, clean=True)
    note = f"Blacked out {count} place{'s' if count != 1 else ''} on {len(pages_hit)} page{'s' if len(pages_hit) != 1 else ''}. Document details (author, title) and attachments were removed."
    if no_text and wants_text:
        note += f" {len(no_text)} page{'s have' if len(no_text) != 1 else ' has'} no text (scans): words there can only be removed with boxes, or after OCR PDF."
    return Result([Out(dest, f"{stem(f.name)}-redacted.pdf", PDF_MIME)], note)


# ------------------------------------------------------------------ Background removal
BG_MODEL = "/opt/models/isnet-general-use.onnx"


def _cutout_mask(im):
    """Foreground mask (L, image size) from the IS-Net general model (CPU, 1024 × 1024 input)."""
    import numpy as np
    import onnxruntime as ort
    from PIL import Image

    so = ort.SessionOptions()
    so.intra_op_num_threads, so.inter_op_num_threads = 2, 1
    try:
        sess = ort.InferenceSession(BG_MODEL, so, providers=["CPUExecutionProvider"])
    except Exception:  # noqa: BLE001
        raise ToolError("Background removal isn't available on this server right now.") from None
    x = np.asarray(im.convert("RGB").resize((1024, 1024), Image.BILINEAR), dtype=np.float32) / 255.0 - 0.5
    out = sess.run(None, {sess.get_inputs()[0].name: x.transpose(2, 0, 1)[None]})[0][0][0]
    lo, hi = float(out.min()), float(out.max())
    m = (out - lo) / (hi - lo + 1e-8)
    return Image.fromarray((m * 255).astype(np.uint8)).resize(im.size, Image.BILINEAR)


def image_remove_bg(ins: list[In], o: dict, work: Path) -> list[Out]:
    from PIL import Image

    bg = o.get("background") or "transparent"
    fill = {"transparent": None, "white": "#ffffff"}.get(bg, "")
    if bg == "colour":
        fill = str(o.get("colour") or "").strip()
        if not (len(fill) == 7 and fill[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in fill[1:])):
            raise ToolError("Enter the background colour as #RRGGBB, for example #1e90ff.")
    elif fill == "":
        raise ToolError("Invalid background option.")

    def fn(im, f, d):
        if im.width * im.height > 40_000_000:
            raise ToolError("Images up to 40 megapixels can have their background removed.")
        rgba = im.convert("RGBA")
        mask = _cutout_mask(rgba)
        if rgba.getchannel("A").getextrema() != (255, 255):  # keep areas that were already transparent
            from PIL import ImageChops

            mask = ImageChops.multiply(mask, rgba.getchannel("A"))
        rgba.putalpha(mask)
        if o.get("crop"):
            box = mask.point(lambda a: 255 if a > 24 else 0).getbbox()
            if box:
                rgba = rgba.crop(box)
        if fill:
            out = Image.new("RGBA", rgba.size, fill)
            out.alpha_composite(rgba)
            return _img_save(out.convert("RGB"), "png", d)
        return _img_save(rgba, "png", d)

    outs = _per_image(ins, work, fn, "-no-bg")
    return outs


PROCESSORS = {
    "pdf_watermark": pdf_watermark, "pdf_stamp": pdf_stamp, "pdf_redact": pdf_redact, "image_remove_bg": image_remove_bg,
    "pdf_page_numbers": pdf_page_numbers, "pdf_to_text": pdf_to_text,
    "pdf_merge": pdf_merge, "pdf_split": pdf_split, "pdf_select": pdf_select, "pdf_reorder": pdf_reorder,
    "pdf_insert": pdf_insert, "pdf_rotate": pdf_rotate, "pdf_protect": pdf_protect, "pdf_unlock": pdf_unlock,
    "pdf_compress": pdf_compress, "pdf_to_images": pdf_to_images, "images_to_pdf": images_to_pdf,
    "pdf_ocr": pdf_ocr, "pdf_to_docx": pdf_to_docx, "pdf_to_xlsx": pdf_to_xlsx, "pdf_to_pptx": pdf_to_pptx,
    "office_to_pdf": office_to_pdf, "text_to_pdf": text_to_pdf,
    "image_resize": image_resize, "image_compress": image_compress, "image_crop": image_crop,
    "exam_photo_signature": exam_photo_signature,
    "image_rotate": image_rotate, "image_convert": image_convert,
    "zip_create": zip_create, "zip_extract": zip_extract, "archive_extract": archive_extract,
    "pdf_resize": pdf_resize, "ico_generate": ico_generate, "favicon_generate": favicon_generate,
    "html_to_pdf": html_to_pdf, "web_to_pdf": web_to_pdf,
}
