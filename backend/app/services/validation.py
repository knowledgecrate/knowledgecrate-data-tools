"""Upload content validation: magic bytes, structure, dimensions, archive limits.

Never trusts the client-supplied Content-Type or extension alone.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from app.config import get_settings


class ValidationFailed(ValueError):
    pass


OOXML = {
    "word/": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xl/": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ppt/": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
ODF = {
    b"application/vnd.oasis.opendocument.text": "application/vnd.oasis.opendocument.text",
    b"application/vnd.oasis.opendocument.spreadsheet": "application/vnd.oasis.opendocument.spreadsheet",
    b"application/vnd.oasis.opendocument.presentation": "application/vnd.oasis.opendocument.presentation",
}
OLE_EXT = {".doc": "application/msword", ".xls": "application/vnd.ms-excel", ".ppt": "application/vnd.ms-powerpoint"}

ZIP_MAX_ENTRIES = 200
ZIP_MAX_TOTAL = 200 * 1024 * 1024
ZIP_MAX_RATIO = 100


def sniff(path: Path, ext: str) -> str:
    """Detect MIME from content. Returns a MIME string or raises."""
    with path.open("rb") as f:
        head = f.read(4096)
    if head.startswith(b"%PDF-") or b"%PDF-" in head[:1024]:
        return "application/pdf"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if head[:2] == b"BM":
        return "image/bmp"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    if head[4:8] == b"ftyp":  # ISO media: HEIF (iPhone photos) or AVIF, told apart by the brands
        brands = {head[i:i + 4] for i in range(8, min(len(head), 8 + int.from_bytes(head[:4], "big")), 4)}
        if brands & {b"avif", b"avis"}:
            return "image/avif"
        if brands & {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}:
            return "image/heic"
    if head[:4] == b"\x00\x00\x01\x00" and ext == ".ico":
        return "image/x-icon"
    if head.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "application/x-7z-compressed"  # contents are checked while unpacking, in the sandboxed worker
    if head.startswith(b"Rar!\x1a\x07\x00") or head.startswith(b"Rar!\x1a\x07\x01\x00"):
        return "application/vnd.rar"
    if head.startswith(b"{\\rtf"):
        return "application/rtf"
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        if ext in OLE_EXT:
            return OLE_EXT[ext]
        raise ValidationFailed("Unsupported legacy Office file.")
    if head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06"):
        return _sniff_zip(path)
    # text-like formats: must decode as UTF-8 (BOM allowed) without NULs
    try:
        sample = head.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            # tolerate a multibyte sequence split at the 4096 boundary
            sample = head[:-4].decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValidationFailed("File type not recognised.") from None
    if "\x00" in sample:
        raise ValidationFailed("File type not recognised.")
    stripped = sample.lstrip()
    low = stripped[:1000].lower()
    if ext == ".svg" and "<svg" in low:
        return "image/svg+xml"
    if ext in (".html", ".htm") and ("<html" in low or "<!doctype html" in low or "<body" in low or "<p" in low or "<div" in low):
        return "text/html"
    if ext == ".json" or stripped[:1] in "[{":
        return "application/json"
    if ext == ".xml" or stripped.startswith("<?xml"):
        return "application/xml"
    if ext == ".csv":
        return "text/csv"
    return "text/plain"


def _sniff_zip(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if "mimetype" in names:
                mt = z.read("mimetype")[:100]
                for k, v in ODF.items():
                    if mt == k:
                        return v
            if "[Content_Types].xml" in names:
                for prefix, mime in OOXML.items():
                    if any(n.startswith(prefix) for n in names):
                        return mime
    except zipfile.BadZipFile:
        raise ValidationFailed("Corrupt ZIP-based file.") from None
    return "application/zip"


def check_zip_limits(path: Path) -> None:
    """Reject archive bombs and path traversal before any extraction."""
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            if len(infos) > ZIP_MAX_ENTRIES * 5:  # Office files have many parts; still bounded
                raise ValidationFailed("Archive has too many entries.")
            total = 0
            for i in infos:
                total += i.file_size
                if i.compress_size and i.file_size / max(i.compress_size, 1) > ZIP_MAX_RATIO and i.file_size > 1_000_000:
                    raise ValidationFailed("Archive compression ratio is suspicious.")
                n = i.filename
                if n.startswith("/") or ".." in n.replace("\\", "/").split("/") or ":" in n:
                    raise ValidationFailed("Archive contains unsafe paths.")
                if i.flag_bits & 0x1:
                    raise ValidationFailed("Encrypted archives are not supported.")
            if total > ZIP_MAX_TOTAL:
                raise ValidationFailed("Archive expands to more than 200 MB.")
    except zipfile.BadZipFile:
        raise ValidationFailed("Corrupt archive.") from None


def check_pdf(path: Path) -> None:
    import pikepdf

    try:
        with pikepdf.open(path) as pdf:
            if len(pdf.pages) > get_settings().max_pdf_pages:
                raise ValidationFailed(f"PDF has more than {get_settings().max_pdf_pages} pages.")
    except pikepdf.PasswordError:
        return  # encrypted PDFs are allowed (unlock tool); processors handle them
    except pikepdf.PdfError:
        raise ValidationFailed("The PDF is damaged or not a valid PDF.") from None


def register_image_formats() -> None:
    """HEIC/HEIF via pillow-heif (AVIF and ICO are built into Pillow)."""
    import pillow_heif

    pillow_heif.register_heif_opener()


_SVG_URL = re.compile(r"url\(\s*['\"]?\s*([^'\")\s]*)", re.I)


def check_svg(data: bytes) -> None:
    """SVG is XML that can point outside itself. Allow only self-contained drawings: no DTD or
    entities, no scripts, and every link/url() must be an in-document #id or a data: image."""
    import defusedxml.ElementTree as DET

    if len(data) > 10 * 1024 * 1024:
        raise ValidationFailed("SVG files are limited to 10 MB.")
    try:
        root = DET.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except Exception:
        raise ValidationFailed("The SVG is not valid or contains a DTD or entities, which are not allowed.") from None
    if not root.tag.lower().endswith("svg"):
        raise ValidationFailed("Not an SVG image.")
    safe = lambda v: v.strip().startswith("#") or v.strip().lower().startswith("data:image/")  # noqa: E731
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1].lower()
        if tag in ("script", "foreignobject"):
            raise ValidationFailed("SVGs with scripts or embedded HTML are not supported.")
        for k, v in el.attrib.items():
            if k.rsplit("}", 1)[-1].lower() == "href" and not safe(v):
                raise ValidationFailed("The SVG links to an outside file or address. Embed images as data: URIs instead.")
            if k.lower() == "style" and any(not safe(u) for u in _SVG_URL.findall(v) if u):
                raise ValidationFailed("The SVG refers to an outside file or address.")
        if tag == "style" and el.text and ("@import" in el.text.lower() or any(not safe(u) for u in _SVG_URL.findall(el.text) if u)):
            raise ValidationFailed("The SVG refers to an outside file or address.")


def check_image(path: Path) -> None:
    from PIL import Image

    register_image_formats()
    Image.MAX_IMAGE_PIXELS = get_settings().max_image_pixels
    try:
        with Image.open(path) as im:
            w, h = im.size
            if w * h > get_settings().max_image_pixels:
                raise ValidationFailed("Image dimensions are too large.")
            im.verify()
    except Image.DecompressionBombError:
        raise ValidationFailed("Image dimensions are too large.") from None
    except ValidationFailed:
        raise
    except Exception:
        raise ValidationFailed("The image is damaged or unsupported.") from None


def validate_file(path: Path, ext: str, accepts: tuple[str, ...]) -> str:
    mime = sniff(path, ext)
    if accepts and mime not in accepts:
        raise ValidationFailed(f"This tool does not accept {mime} files.")
    if mime == "application/pdf":
        check_pdf(path)
    elif mime == "image/svg+xml":
        check_svg(path.read_bytes())
    elif mime.startswith("image/"):
        check_image(path)
    elif mime == "application/zip" or mime in OOXML.values() or mime in ODF.values():
        check_zip_limits(path)
    return mime
