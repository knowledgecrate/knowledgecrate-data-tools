"""Code registry of implemented tools.

Only tools listed here can ever be shown publicly. The `tools` DB table lets
admins hide, reorder or feature them, but cannot add unimplemented tools.

mode:
  client - runs entirely in the browser (no upload)
  api    - small synchronous API call (no stored files)
  job    - uploaded files processed by the Celery worker
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from app.content import CATEGORIES as PACK_CATEGORIES
from app.tools.faqs import TOOL_FAQS
from app.tools.seo_text import TOOL_TEXT, description_for, title_for
from app.tools.steps import STEPS

Mode = Literal["client", "api", "job"]

PDF = ["application/pdf"]
IMAGES = ["image/jpeg", "image/png", "image/webp", "image/gif", "image/bmp", "image/tiff", "image/heic", "image/avif", "image/x-icon"]
SVG = ["image/svg+xml"]
HTML = ["text/html"]
# Every raster format the server reads (HEIC = iPhone photos), plus SVG where the tool can use vectors
ANY_IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".ico")
DOCX = ["application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/msword", "application/vnd.oasis.opendocument.text", "application/rtf"]
XLSX = ["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/vnd.ms-excel", "application/vnd.oasis.opendocument.spreadsheet"]
PPTX = ["application/vnd.openxmlformats-officedocument.presentationml.presentation", "application/vnd.ms-powerpoint", "application/vnd.oasis.opendocument.presentation"]
TEXT = ["text/plain"]
ZIP = ["application/zip"]
SEVEN_Z = ["application/x-7z-compressed"]
RAR = ["application/vnd.rar"]
ANY_UPLOAD = PDF + IMAGES + DOCX + XLSX + PPTX + TEXT + ["text/csv", "application/json", "application/xml"]

# How each job processor behaves as a workflow step (services/workflows.py, worker/workflow.py):
#   "each": runs once per file;  "all": runs once with every file (merge, images to PDF, ZIP).
#   second value: the types it produces, used to offer only steps that can take them.
# A processor missing here can't be a step: insert needs two different PDFs, web page to PDF a web address.
# Every new job tool must be listed here or in WORKFLOW_EXCLUDED (a test enforces it).
_RASTER_OUT = ["image/jpeg", "image/png", "image/webp"]
WORKFLOW_IO: dict[str, tuple[str, list[str]]] = {
    "pdf_merge": ("all", PDF), "pdf_split": ("each", PDF), "pdf_select": ("each", PDF), "pdf_reorder": ("each", PDF),
    "pdf_rotate": ("each", PDF), "pdf_resize": ("each", PDF), "pdf_watermark": ("each", PDF),
    "pdf_page_numbers": ("each", PDF), "pdf_protect": ("each", PDF), "pdf_unlock": ("each", PDF),
    "pdf_compress": ("each", PDF), "pdf_ocr": ("each", PDF), "pdf_to_text": ("each", TEXT),
    "pdf_to_images": ("each", ["image/jpeg", "image/png"]), "pdf_to_docx": ("each", DOCX[:1]),
    "pdf_to_xlsx": ("each", XLSX[:1]), "pdf_to_pptx": ("each", PPTX[:1]), "images_to_pdf": ("all", PDF),
    "image_resize": ("each", _RASTER_OUT), "image_compress": ("each", _RASTER_OUT), "image_crop": ("each", _RASTER_OUT),
    "exam_photo_signature": ("each", ["image/jpeg"]),
    "image_rotate": ("each", _RASTER_OUT), "image_convert": ("each", _RASTER_OUT), "ico_generate": ("each", ["image/x-icon"]),
    "favicon_generate": ("each", ZIP), "office_to_pdf": ("each", PDF), "html_to_pdf": ("each", PDF),
    "text_to_pdf": ("each", PDF), "zip_create": ("all", ZIP), "zip_extract": ("each", ANY_UPLOAD),
    "archive_extract": ("each", ANY_UPLOAD), "pdf_stamp": ("each", PDF), "pdf_redact": ("each", PDF),
    "image_remove_bg": ("each", ["image/png"]),
}
WORKFLOW_EXCLUDED = {"pdf_insert", "web_to_pdf"}
# Narrower inputs inside a workflow: the watermark takes images only as a logo, which workflows don't allow.
WORKFLOW_TAKES: dict[str, tuple[list[str], tuple[str, ...]]] = {"pdf_watermark": (PDF, (".pdf",))}
# Steps that pack several results into one ZIP: inside a workflow the ZIP is unpacked for the next step.
WORKFLOW_EXPAND = {"pdf_split", "pdf_to_images"}
# Steps whose results are files from the user's archive: their types are checked again like uploads.
WORKFLOW_UNPACKS = {"zip_extract", "archive_extract"}

CATEGORIES: list[dict[str, Any]] = [
    {"slug": "pdf", "name": "PDF tools", "description": "Merge, split, compress, protect and convert PDFs."},
    {"slug": "image", "name": "Image tools", "description": "Resize, compress, crop, rotate and convert images."},
    {"slug": "json", "name": "JSON tools", "description": "Format, validate, compare and convert JSON."},
    {"slug": "xml", "name": "XML tools", "description": "Format, validate, query and convert XML safely."},
    {"slug": "convert", "name": "Converters", "description": "Convert Office documents, text and data formats."},
    {"slug": "developer", "name": "Developer tools", "description": "Encoders, hashes, UUIDs and timestamps."},
    {"slug": "archive", "name": "Archive & text", "description": "ZIP files and everyday text utilities."},
    {"slug": "codes", "name": "QR & barcode tools", "description": "QR codes, password-protected QR codes and barcodes."},
    {"slug": "calculators", "name": "Calculators", "description": "Units, area, CBM/CFT and currency."},
]
# Intro lines from the content pack (the database copy is updated by migration 0015, unless an admin changed it)
for _c in CATEGORIES:
    _c["description"] = PACK_CATEGORIES.get(_c["slug"], {}).get("short") or _c["description"]


@dataclass(frozen=True)
class Option:
    name: str
    type: Literal["select", "int", "text", "password", "pages", "bool", "order"]
    label: str
    default: Any = None
    choices: tuple[tuple[str, str], ...] = ()
    min: int | None = None
    max: int | None = None
    required: bool = False
    help: str = ""
    hidden: bool = False  # set by a visual editor (e.g. page thumbnails), not shown as a form field
    show_if: tuple[str, str] | None = None  # (option, value): only shown, and only used, when that option has that value ("!v": any other value)

    def public(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if v not in (None, (), "")}
        if self.choices:
            d["choices"] = [{"value": v, "label": lbl} for v, lbl in self.choices]
        if self.show_if:
            d["show_if"] = {"option": self.show_if[0], "value": self.show_if[1]}
        if not self.hidden:
            d.pop("hidden", None)
        if self.type == "password":
            d.pop("default", None)
        return d


@dataclass(frozen=True)
class ToolDef:
    slug: str
    category: str
    name: str
    short: str
    mode: Mode
    processor: str | None = None  # worker processor id for job tools
    accepts: tuple[str, ...] = ()
    extensions: tuple[str, ...] = ()
    min_files: int = 1
    max_files: int = 1
    options: tuple[Option, ...] = ()
    preset: dict = field(default_factory=dict)  # fixed options merged into user options
    popular: bool = False
    steps: tuple[str, ...] = ()
    faqs: tuple[tuple[str, str], ...] = ()
    related: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    same_as: str = ""  # slug of the main page when two tools are the same page at two addresses (canonical link)
    input: Literal["files", "url"] = "files"  # job tools: uploaded files, or a web address the API fetches

    def workflow_takes(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """(mime types, extensions) this tool accepts as a workflow step."""
        if self.processor in WORKFLOW_TAKES:
            mimes, exts = WORKFLOW_TAKES[self.processor]
            return tuple(mimes), exts
        return self.accepts, self.extensions

    @property
    def path(self) -> str:
        return f"/{self.category}/{self.slug}"

    def public(self) -> dict:
        return {
            "slug": self.slug,
            "category": self.category,
            "path": self.path,
            "name": self.name,
            "short": self.short,
            "mode": self.mode,
            "accepts": list(self.accepts),
            "extensions": list(self.extensions),
            "min_files": self.min_files,
            "max_files": self.max_files,
            "options": [o.public() for o in self.options],
            "steps": list(self.steps),
            "faqs": [{"q": q, "a": a} for q, a in self.faqs],
            "related": list(self.related),
            "keywords": list(self.keywords),
            "input": self.input,
            "title": title_for(self.slug, self.name),
            "description": description_for(self.slug, self.short),
            **({"canonical": TOOLS_BY_SLUG[self.same_as].path} if self.same_as else {}),
            **({"workflow": {"each": io[0] == "each", "makes": list(io[1]), "takes": list(self.workflow_takes()[0]),
                             "extensions": list(self.workflow_takes()[1])}}
               if self.mode == "job" and self.input == "files" and (io := WORKFLOW_IO.get(self.processor or "")) else {}),
        }


OCR_CHOICES = (("eng", "English"), ("hin", "Hindi (हिन्दी)"), ("ben", "Bengali (বাংলা)"), ("mar", "Marathi (मराठी)"),
               ("tel", "Telugu (తెలుగు)"), ("tam", "Tamil (தமிழ்)"), ("guj", "Gujarati (ગુજરાતી)"), ("urd", "Urdu (اردو)"),
               ("kan", "Kannada (ಕನ್ನಡ)"), ("ori", "Odia (ଓଡ଼ିଆ)"), ("mal", "Malayalam (മലയാളം)"),
               ("chi_sim", "Chinese, simplified (简体中文)"), ("chi_tra", "Chinese, traditional (繁體中文)"),
               ("spa", "Spanish (Español)"), ("ara", "Arabic (العربية)"), ("fra", "French (Français)"),
               ("por", "Portuguese (Português)"), ("rus", "Russian (Русский)"))
PAPER_CHOICES = (("a4", "A4 (210 × 297 mm)"), ("a3", "A3 (297 × 420 mm)"), ("a5", "A5 (148 × 210 mm)"),
                 ("letter", "Letter (8.5 × 11 in)"), ("legal", "Legal (8.5 × 14 in)"), ("tabloid", "Tabloid (11 × 17 in)"),
                 ("custom", "Custom size"))
PAGES_HELP = "Page numbers and ranges, e.g. 1-3,5,8-10. Pages start at 1."
PRIVACY_FAQ = ("What happens to my files?", "Files are processed on KnowledgeCrate's own server, never sent to third parties, and deleted automatically after 60 minutes, or after 24 hours on Pro. You can delete them sooner yourself.")
CLIENT_FAQ = ("Is my data uploaded?", "No. This tool runs entirely in your browser; the content never leaves your device.")

_IMG_FORMATS = (("jpeg", "JPG"), ("png", "PNG"), ("webp", "WebP"))


# Tools whose own questions already say what happens to the data (content pack, Part 0)
OWN_PRIVACY_ANSWER = {"sign-pdf", "add-text-to-image"}


def _t(**kw) -> ToolDef:
    """Intro line and questions from the content pack: its questions first, the tool's own next, the general one last."""
    kw.setdefault("steps", STEPS.get(kw["slug"], ()))
    text = TOOL_TEXT.get(kw["slug"], {})
    if text.get("short"):
        kw["short"] = text["short"]
    faqs = tuple((f["q"], f["a"]) for f in text.get("faqs", ())) + tuple(kw.get("faqs", ())) + TOOL_FAQS.get(kw["slug"], ())
    if kw.get("mode") == "job":
        faqs += (PRIVACY_FAQ,)
    elif kw.get("mode") == "client" and kw["slug"] not in OWN_PRIVACY_ANSWER:
        faqs += (CLIENT_FAQ,)
    kw["faqs"] = faqs
    return ToolDef(**kw)


TOOLS: list[ToolDef] = [
    # ------------------------------------------------------------ PDF
    _t(slug="merge-pdf", category="pdf", name="Merge PDF", short="Combine multiple PDFs into one document in the order you choose.",
       mode="job", processor="pdf_merge", accepts=tuple(PDF), extensions=(".pdf",), min_files=2, max_files=20, popular=True,
       related=("split-pdf", "rearrange-pages", "compress-pdf"), keywords=("combine pdf", "join pdf")),
    _t(slug="split-pdf", category="pdf", name="Split PDF", short="Split a PDF into single pages or custom ranges, delivered as a ZIP.",
       mode="job", processor="pdf_split", accepts=tuple(PDF), extensions=(".pdf",), popular=True,
       options=(Option("mode", "select", "Split mode", "each", (("each", "Every page"), ("ranges", "Custom ranges"))),
                Option("ranges", "text", "Ranges (one output per range)", "", help="e.g. 1-3;4-6;7")),
       related=("extract-pages", "merge-pdf")),
    _t(slug="compress-pdf", category="pdf", name="Compress PDF", short="Reduce PDF file size while keeping it readable, or shrink it to an exact size such as 200 KB.",
       mode="job", processor="pdf_compress", accepts=tuple(PDF), extensions=(".pdf",), popular=True,
       options=(Option("level", "select", "Compression", "ebook", (("screen", "Strong (72 dpi)"), ("ebook", "Recommended (150 dpi)"), ("printer", "Light (300 dpi)"), ("target", "Target file size"))),
                Option("target_kb", "int", "Target size (KB)", 500, min=10, max=200000, show_if=("level", "target"),
                       help="The result will be at or under this size where possible. 1 MB = 1024 KB.")),
       faqs=(("Can I compress to an exact size?", "Choose \"Target file size\" and enter the size in KB, for example 200 KB for an upload form. KnowledgeCrate lowers image resolution and quality step by step and keeps the best-looking result that fits. If the PDF is mostly text it may not shrink that far; you then get the smallest readable version and a note saying so."),),
       related=("merge-pdf", "pdf-to-images"), keywords=("reduce pdf size", "pdf under 200kb", "pdf size reducer")),
    _t(slug="extract-pages", category="pdf", name="Extract pages", short="Create a new PDF containing only the pages you select.",
       mode="job", processor="pdf_select", accepts=tuple(PDF), extensions=(".pdf",),
       options=(Option("pages", "pages", "Pages to keep", "", required=True, max=5000, help=PAGES_HELP),), preset={"action": "keep"},
       related=("delete-pages", "split-pdf")),
    _t(slug="delete-pages", category="pdf", name="Delete pages", short="Remove selected pages from a PDF.",
       mode="job", processor="pdf_select", accepts=tuple(PDF), extensions=(".pdf",),
       options=(Option("pages", "pages", "Pages to delete", "", required=True, max=5000, help=PAGES_HELP),), preset={"action": "delete"},
       related=("extract-pages", "rearrange-pages")),
    _t(slug="rearrange-pages", category="pdf", name="Rearrange pages", short="Drag PDF pages into a new order and drop the ones you don't need.",
       mode="job", processor="pdf_reorder", accepts=tuple(PDF), extensions=(".pdf",),
       options=(Option("order", "pages", "New page order", "", required=True, max=5000, help="Pages in the new order, e.g. 3,1,2,4-10. Pages you leave out are removed."),),
       related=("rotate-pdf", "delete-pages")),
    _t(slug="insert-pages", category="pdf", name="Insert pages", short="Insert the pages of a second PDF into the first at a chosen position.",
       mode="job", processor="pdf_insert", accepts=tuple(PDF), extensions=(".pdf",), min_files=2, max_files=2,
       options=(Option("after_page", "int", "Insert after page (0 = at start)", 0, min=0, max=10000),),
       related=("merge-pdf", "rearrange-pages")),
    _t(slug="rotate-pdf", category="pdf", name="Rotate PDF", short="Rotate all or selected PDF pages by 90, 180 or 270 degrees.",
       mode="job", processor="pdf_rotate", accepts=tuple(PDF), extensions=(".pdf",),
       options=(Option("angle", "select", "Rotation", "90", (("90", "90° clockwise"), ("180", "180°"), ("270", "90° anticlockwise"))),
                Option("pages", "pages", "Pages (blank = all)", "", max=5000, help=PAGES_HELP),
                Option("rotations", "text", "Per-page rotation", "", max=10000, hidden=True,
                       help="Set by the page previews, e.g. 1:90,3:180. Overrides rotation and pages.")),
       related=("rearrange-pages",)),
    _t(slug="resize-pdf", category="pdf", name="Resize PDF pages", short="Change the page size (A3, A4, A5, Letter, Legal…): scale the content to fit, or keep it the same size and centre it.",
       mode="job", processor="pdf_resize", accepts=tuple(PDF), extensions=(".pdf",),
       options=(Option("size", "select", "New page size", "a4", PAPER_CHOICES),
                Option("width_mm", "int", "Width (mm)", 210, min=20, max=2000, show_if=("size", "custom")),
                Option("height_mm", "int", "Height (mm)", 297, min=20, max=2000, show_if=("size", "custom")),
                Option("mode", "select", "Content", "fit", (("fit", "Scale to fit (shrink or enlarge), centred"),
                                                          ("shrink", "Shrink only if too big, otherwise keep size and centre"),
                                                          ("actual", "Keep the original size, centred (may crop if the new page is smaller)"))),
                Option("orientation", "select", "Orientation", "auto", (("auto", "Same as each page"), ("portrait", "Portrait"), ("landscape", "Landscape"))),
                Option("margin_mm", "int", "Margin (mm)", 0, min=0, max=50)),
       faqs=(("Is the text still sharp?", "Yes. Pages are placed as vectors, so text and drawings are not turned into images. Links, form fields and comments are not carried over."),
             ("A3 to A4 or A4 to A3?", "Pick the new size and \"Scale to fit\": the content shrinks or grows to fill the new page while keeping its proportions.")),
       related=("rotate-pdf", "compress-pdf"), keywords=("a3 to a4", "a4 to a3", "legal to a4", "change pdf page size", "scale pdf")),
    _t(slug="watermark-pdf", category="pdf", name="Add watermark to PDF", short="Stamp text (e.g. CONFIDENTIAL, गोपनीय) or your logo on PDF pages: diagonal, centred, top, bottom or tiled.",
       mode="job", processor="pdf_watermark", accepts=tuple(PDF + IMAGES + SVG), extensions=(".pdf",) + ANY_IMAGE_EXT + (".svg",),
       min_files=1, max_files=2,
       options=(Option("kind", "select", "Watermark", "text", (("text", "Text"), ("image", "Image or logo (add it with the PDF)"))),
                Option("text", "text", "Text", "CONFIDENTIAL", max=100, show_if=("kind", "text")),
                Option("colour", "select", "Colour", "grey", (("grey", "Grey"), ("red", "Red"), ("blue", "Blue"), ("green", "Green"), ("black", "Black")),
                       show_if=("kind", "text")),
                Option("position", "select", "Position", "diagonal", (("diagonal", "Diagonal across the page"), ("center", "Centre"),
                                                                     ("top", "Top"), ("bottom", "Bottom"), ("tiled", "Repeated (tiled)"))),
                Option("size", "select", "Size", "medium", (("small", "Small"), ("medium", "Medium"), ("large", "Large"))),
                Option("opacity", "int", "Opacity (%)", 30, min=5, max=100, help="Lower is fainter. 20–40% keeps the page readable."),
                Option("layer", "select", "Layer", "over", (("over", "On top of the content"), ("under", "Behind the content (hidden by solid backgrounds, e.g. scans)"))),
                Option("pages", "pages", "Pages (blank = all)", "", max=5000, help=PAGES_HELP)),
       faqs=(("Can it be removed?", "A watermark is added on top of (or under) the page content as a separate layer. It discourages copying but anyone with a PDF editor can remove it; it is not protection. For that, use Protect PDF."),
             ("Which languages work?", "Latin, Hindi and other Indian scripts, Arabic and Hebrew text are drawn with Noto fonts and shaped correctly."),
             ("Which image works best?", "A PNG logo with a transparent background. JPG, WebP, SVG and other images also work.")),
       related=("page-numbers-pdf", "protect-pdf"), keywords=("watermark pdf", "add logo to pdf", "confidential stamp pdf", "draft watermark")),
    _t(slug="sign-pdf", category="pdf", name="Sign PDF", short="Draw, type or upload your signature and place it on any PDF page, with the date if you like. Works in your browser.",
       mode="client", popular=True,
       faqs=(("Is this a digital signature?", "No. It puts a picture of your signature on the page, like signing a printout and scanning it. A digital certificate signature (with a DSC or Aadhaar eSign) is a different thing that this tool does not make."),
             ("Is my PDF uploaded?", "No. The PDF opens in your browser and the signed copy is made there, so neither the file nor your signature reaches our server."),
             ("Can I sign every page?", "Yes. Place your signature or initials once, then use \"Copy to every page\"."),
             ("Why does it say existing signatures stop being valid?", "A PDF that was already signed with a digital certificate is sealed. Adding anything to it, even a picture, changes the file, so PDF readers then show the earlier certificate signature as broken.")),
       related=("stamp-pdf", "redact-pdf", "protect-pdf"), keywords=("sign pdf online", "add signature to pdf", "e-sign pdf free", "put signature on pdf")),
    _t(slug="stamp-pdf", category="pdf", name="Stamp PDF", short="Put a rubber stamp such as APPROVED, PAID or RECEIVED, with an optional date, on PDF pages.",
       mode="job", processor="pdf_stamp", accepts=tuple(PDF), extensions=(".pdf",),
       options=(Option("stamp", "select", "Stamp", "approved", (("approved", "APPROVED"), ("paid", "PAID"), ("received", "RECEIVED"), ("draft", "DRAFT"), ("confidential", "CONFIDENTIAL"), ("copy", "COPY"), ("original", "ORIGINAL"), ("rejected", "REJECTED"), ("void", "VOID"), ("urgent", "URGENT"), ("custom", "Your own text"))),
                Option("text", "text", "Stamp text", "", max=40, show_if=("stamp", "custom"), help="Up to 40 characters, any language."),
                Option("date", "select", "Date on the stamp", "today", (("today", "Today's date"), ("custom", "A date I type"), ("none", "No date"))),
                Option("date_text", "text", "Date", "", max=40, show_if=("date", "custom"), help="As you want it printed, e.g. 23 Dec 2026."),
                Option("colour", "select", "Colour", "auto", (("auto", "Usual colour for this stamp"), ("red", "Red"), ("blue", "Blue"), ("green", "Green"), ("black", "Black"))),
                Option("position", "select", "Position", "top-right", (("top-right", "Top right"), ("top-left", "Top left"), ("top-center", "Top centre"), ("center", "Centre"),
                                                                       ("bottom-left", "Bottom left"), ("bottom-center", "Bottom centre"), ("bottom-right", "Bottom right"))),
                Option("size", "select", "Size", "medium", (("small", "Small"), ("medium", "Medium"), ("large", "Large"))),
                Option("tilt", "bool", "Tilt it slightly, like a hand-pressed stamp", True),
                Option("opacity", "int", "Strength (%)", 85, min=20, max=100, help="Lower lets the page show through."),
                Option("which", "select", "Pages", "first", (("first", "First page"), ("last", "Last page"), ("all", "Every page"), ("custom", "Pages I choose"))),
                Option("pages", "pages", "Pages to stamp", "", max=5000, show_if=("which", "custom"), help=PAGES_HELP)),
       faqs=(("How is a stamp different from a watermark?", "A watermark is a faint mark across the page that discourages copying. A stamp is a bold, framed mark in a corner that records a status, such as PAID or RECEIVED, usually with a date."),
             ("Which date is used for \"Today's date\"?", "The date in India (IST) when the file is processed. Choose \"A date I type\" to print any other date or wording."),
             ("Can I stamp many PDFs at once?", "Yes: make it a step in a workflow, or a mail rule that stamps every invoice that arrives by email.")),
       related=("watermark-pdf", "sign-pdf", "page-numbers-pdf"), keywords=("approved stamp pdf", "paid stamp on invoice", "received stamp pdf", "rubber stamp pdf")),
    _t(slug="redact-pdf", category="pdf", name="Redact PDF", short="Black out text and areas in a PDF for good: what's under the boxes is removed from the file, not just covered.",
       mode="job", processor="pdf_redact", accepts=tuple(PDF), extensions=(".pdf",),
       options=(Option("areas", "text", "Boxes drawn on the pages", "", max=20000, hidden=True),
                Option("words", "text", "Words or phrases to black out", "", max=500, help="Separate them with commas. Upper and lower case are treated alike."),
                Option("emails", "bool", "Email addresses", False),
                Option("phones", "bool", "Phone numbers", False),
                Option("ids", "bool", "PAN, Aadhaar and card numbers", False)),
       faqs=(("Is the text really gone?", "Yes. Text, drawings and image pixels under each box are removed from the file before it is saved, so they can't be copied, searched or uncovered by moving the box. The document's details (author, title) and any attached files are removed too."),
             ("Why wasn't a word found on a scanned page?", "A scan is a picture with no text in it. Draw a box over the word, or run OCR PDF first so the words can be found."),
             ("How are Aadhaar and card numbers recognised?", "By their format and their check digit, so random 12- or 16-digit numbers are left alone. PAN numbers are matched by their pattern (five letters, four digits, one letter). Always check the result before you share it.")),
       related=("protect-pdf", "stamp-pdf", "ocr-pdf"), keywords=("redact pdf", "black out text in pdf", "remove sensitive information pdf", "hide aadhaar number pdf")),
    _t(slug="page-numbers-pdf", category="pdf", name="Add page numbers to PDF", short="Number the pages of a PDF: position, style (1, Page 1 of 10…), start number, skip the cover.",
       mode="job", processor="pdf_page_numbers", accepts=tuple(PDF), extensions=(".pdf",),
       options=(Option("position", "select", "Position", "bottom-center", (("bottom-center", "Bottom centre"), ("bottom-right", "Bottom right"),
                                                                          ("bottom-left", "Bottom left"), ("top-center", "Top centre"),
                                                                          ("top-right", "Top right"), ("top-left", "Top left"))),
                Option("format", "select", "Style", "n", (("n", "1"), ("page_n", "Page 1"), ("page_n_of", "Page 1 of 10"), ("n_of", "1 / 10"), ("dash", "- 1 -"))),
                Option("start_at", "int", "First number", 1, min=0, max=100000),
                Option("skip_first", "bool", "Don't number the first page (cover)", False),
                Option("font_size", "int", "Text size (pt)", 11, min=6, max=48),
                Option("margin_mm", "int", "Distance from the edge (mm)", 12, min=3, max=50)),
       faqs=(("Does it change my pages?", "No. The numbers are added as text on each page; the existing content stays as it is."),),
       related=("watermark-pdf", "merge-pdf"), keywords=("add page numbers to pdf", "number pdf pages", "pdf pagination")),
    _t(slug="pdf-to-text", category="pdf", name="PDF to text", short="Extract the text of a PDF into a plain .txt file (UTF-8, all languages).",
       mode="job", processor="pdf_to_text", accepts=tuple(PDF), extensions=(".pdf",),
       options=(Option("pages", "pages", "Pages (blank = all)", "", max=5000, help=PAGES_HELP),
                Option("page_breaks", "bool", "Mark where each page starts", True)),
       faqs=(("My PDF is scanned. Why is the result empty?", "Scanned pages are pictures with no text inside. Run OCR PDF first to add a text layer, then extract the text."),
             ("Is the layout kept?", "The text is in reading order, top to bottom. Columns and tables become plain lines; use PDF to Word or PDF to Excel to keep more structure.")),
       related=("ocr-pdf", "pdf-to-word"), keywords=("pdf to txt", "extract text from pdf", "copy text from pdf")),
    _t(slug="protect-pdf", category="pdf", name="Protect PDF", short="Encrypt a PDF with a password (AES-256).",
       mode="job", processor="pdf_protect", accepts=tuple(PDF), extensions=(".pdf",),
       options=(Option("password", "password", "Password", required=True, min=6, max=128),),
       faqs=(("Do you keep my password?", "No. The password is used once to encrypt the file and is removed from the job record when processing finishes."),),
       related=("unlock-pdf",)),
    _t(slug="unlock-pdf", category="pdf", name="Unlock PDF", short="Remove password protection from a PDF you have the password for.",
       mode="job", processor="pdf_unlock", accepts=tuple(PDF), extensions=(".pdf",),
       options=(Option("password", "password", "Current password", required=True, max=128),),
       faqs=(("Can you crack a PDF password?", "No. You must supply the correct password. KnowledgeCrate does not attempt to break encryption."),),
       related=("protect-pdf",)),
    _t(slug="pdf-to-images", category="pdf", name="PDF to images", short="Render each PDF page as a JPG or PNG image.",
       mode="job", processor="pdf_to_images", accepts=tuple(PDF), extensions=(".pdf",), popular=True,
       options=(Option("format", "select", "Image format", "jpeg", (("jpeg", "JPG"), ("png", "PNG"))),
                Option("dpi", "select", "Resolution", "150", (("72", "72 dpi"), ("150", "150 dpi"), ("300", "300 dpi")))),
       related=("images-to-pdf", "compress-pdf")),
    _t(slug="images-to-pdf", category="pdf", name="Images to PDF", short="Combine any images (JPG, PNG, WebP, HEIC, AVIF, SVG, TIFF, GIF, BMP, ICO) into one PDF.",
       mode="job", processor="images_to_pdf", accepts=tuple(IMAGES + SVG), extensions=ANY_IMAGE_EXT + (".svg",),
       max_files=20, popular=True, options=(Option("page_size", "select", "Page size", "fit", (("fit", "Fit image"), ("a4", "A4"), ("letter", "Letter"))),),
       faqs=(("Can I convert iPhone photos (HEIC)?", "Yes. HEIC/HEIF, AVIF and SVG are supported along with the usual formats. SVGs stay sharp (vector) in the PDF; they must be self-contained, without links to outside files."),),
       related=("pdf-to-images", "merge-pdf"), keywords=("jpg to pdf", "png to pdf", "heic to pdf", "svg to pdf", "any image to pdf")),
    _t(slug="jpg-to-pdf", category="pdf", name="JPG to PDF", short="Convert JPG photos into a PDF.",
       mode="job", processor="images_to_pdf", accepts=("image/jpeg",), extensions=(".jpg", ".jpeg"), max_files=20,
       options=(Option("page_size", "select", "Page size", "fit", (("fit", "Fit image"), ("a4", "A4"), ("letter", "Letter"))),),
       related=("png-to-pdf", "images-to-pdf")),
    _t(slug="png-to-pdf", category="pdf", name="PNG to PDF", short="Convert PNG images into a PDF.",
       mode="job", processor="images_to_pdf", accepts=("image/png",), extensions=(".png",), max_files=20,
       options=(Option("page_size", "select", "Page size", "fit", (("fit", "Fit image"), ("a4", "A4"), ("letter", "Letter"))),),
       related=("jpg-to-pdf", "images-to-pdf")),
    _t(slug="ocr-pdf", category="pdf", name="OCR PDF", short="Make scanned PDFs searchable and copyable in 18 languages, including Hindi and 9 more Indian languages.",
       mode="job", processor="pdf_ocr", accepts=tuple(PDF), extensions=(".pdf",),
       options=(Option("language", "select", "Document language", "eng", OCR_CHOICES),
                Option("with_english", "bool", "The document also contains English text", True, show_if=("language", "!eng"),
                       help="Recognises both languages. Slower; turn off for documents with no English.")),
       faqs=(("Which languages are supported?", "English, Hindi, Bengali, Marathi, Telugu, Tamil, Gujarati, Urdu, Kannada, Odia, Malayalam, Chinese (simplified and traditional), Spanish, Arabic, French, Portuguese and Russian."),
             ("Is there a page limit?", "OCR is slow on a small server, so it is limited to 30 pages per file.")),
       related=("pdf-to-word",)),
    _t(slug="pdf-to-word", category="pdf", name="PDF to Word", short="Extract PDF text and paragraphs into an editable DOCX.",
       mode="job", processor="pdf_to_docx", accepts=tuple(PDF), extensions=(".pdf",), popular=True,
       faqs=(("Will the layout be identical?", "No. Text and paragraph order are kept; complex layouts, columns and images are simplified. Scanned PDFs need OCR first."),),
       related=("ocr-pdf", "word-to-pdf")),
    _t(slug="pdf-to-excel", category="pdf", name="PDF to Excel", short="Extract tables from a PDF into an XLSX workbook.",
       mode="job", processor="pdf_to_xlsx", accepts=tuple(PDF), extensions=(".pdf",),
       faqs=(("What if no tables are detected?", "Each page's text lines are placed in rows of a sheet instead, so nothing is lost."),),
       related=("excel-to-pdf", "pdf-to-word")),
    _t(slug="pdf-to-powerpoint", category="pdf", name="PDF to PowerPoint", short="Turn each PDF page into a PowerPoint slide.",
       mode="job", processor="pdf_to_pptx", accepts=tuple(PDF), extensions=(".pdf",),
       faqs=(("Is the slide text editable?", "No. Each slide contains a high-resolution image of the page."),),
       related=("powerpoint-to-pdf",)),
    # ------------------------------------------------------------ Image
    _t(slug="resize-image", category="image", name="Resize image", short="Change image width and height in pixels or by percentage.",
       mode="job", processor="image_resize", accepts=tuple(IMAGES), extensions=(".jpg", ".jpeg", ".png", ".webp"), max_files=20, popular=True,
       options=(Option("width", "int", "Width (px, 0 = auto)", 0, min=0, max=10000),
                Option("height", "int", "Height (px, 0 = auto)", 0, min=0, max=10000),
                Option("percent", "int", "Or scale % (0 = use pixels)", 0, min=0, max=400),
                Option("keep_ratio", "bool", "Keep aspect ratio", True)),
       related=("compress-image", "crop-image")),
    _t(slug="compress-image", category="image", name="Compress image", short="Shrink JPG, PNG and WebP files by quality, or to an exact size in KB for upload forms.",
       mode="job", processor="image_compress", accepts=tuple(IMAGES), extensions=(".jpg", ".jpeg", ".png", ".webp"), max_files=20, popular=True,
       options=(Option("mode", "select", "Compress by", "quality", (("quality", "Quality"), ("target", "Target file size (KB)"))),
                Option("quality", "int", "Quality (10–95)", 75, min=10, max=95, show_if=("mode", "quality")),
                Option("target_kb", "int", "Target size (KB)", 50, min=5, max=10240, show_if=("mode", "target"),
                       help="Each picture ends up at or under this size, e.g. 20, 50 or 100 KB."),
                Option("as_jpg", "bool", "Save as JPG (accepted by most forms)", True, show_if=("mode", "target"))),
       related=("resize-image", "crop-image", "convert-image")),
    _t(slug="exam-photo-signature", category="image", name="Photo & signature resizer for exam forms",
       short="Resize a photo or signature to the exact size in cm and the KB range an exam or job form asks for, such as 10–20 KB.",
       mode="job", processor="exam_photo_signature", accepts=tuple(IMAGES), extensions=(".jpg", ".jpeg", ".png", ".webp"),
       options=(Option("kind", "select", "What are you uploading?", "signature", (("signature", "Signature"), ("photo", "Photo"))),
                Option("width_mm", "int", "Width (mm)", 60, min=10, max=300, help="From the form's instructions, e.g. 6.0 cm = 60 mm."),
                Option("height_mm", "int", "Height (mm)", 20, min=10, max=300),
                Option("dpi", "select", "Resolution", "300", (("300", "300 dpi"), ("200", "200 dpi"), ("100", "100 dpi"))),
                Option("min_kb", "int", "Smallest file size (KB)", 10, min=0, max=4000),
                Option("max_kb", "int", "Largest file size (KB)", 20, min=5, max=5000),
                Option("trim", "bool", "Cut away the blank paper around the signature", True, show_if=("kind", "signature")),
                # set by the crop box over the photo (pixels of the uploaded picture); 0 = crop from the centre
                *(Option(f"crop_{k}", "int", f"Crop {k} (px)", 0, min=0, max=100000, hidden=True, show_if=("kind", "photo"))
                  for k in ("left", "top", "width", "height"))),
       faqs=(("Why does the file need a minimum size?", "Some forms, such as SSC, refuse signatures under 10 KB as well as over 20 KB. A clean signature on white paper can compress below the minimum, so the tool then adds empty padding inside the file. The picture is not changed and every viewer ignores the padding."),
             ("My signature looks faint or tiny on the result.", "Sign with a dark blue or black pen on plain white paper, fill most of the photo with the signature, and keep \"Cut away the blank paper\" on. Forms reject blurred or miniature signatures."),
             ("How do I make a photo for the form?", "Choose Photo. The size changes to 35 × 45 mm and 20 to 50 KB, a common passport-style size; change them if your notice gives other figures. A box appears over your picture in the shape of that size: drag it over your face and pull a corner to make it bigger or smaller. Only what is inside the box is kept. Some recruiters, including SSC, take the photo live during the application instead of accepting an upload."),
             ("It warns that the shape is wide. What does that mean?", "The width you typed is larger than the height, so the photo would come out as a wide strip and may cut off your face. Exam photos are almost always taller than wide. Check the notice: if it really asks for a wide photo, you can go ahead.")),
       related=("compress-image", "crop-image", "resize-image")),
    _t(slug="crop-image", category="image", name="Crop image", short="Crop an image to an exact pixel rectangle.",
       mode="job", processor="image_crop", accepts=tuple(IMAGES), extensions=(".jpg", ".jpeg", ".png", ".webp"),
       options=(Option("left", "int", "Left (px)", 0, min=0, max=100000), Option("top", "int", "Top (px)", 0, min=0, max=100000),
                Option("width", "int", "Width (px)", 100, min=1, max=100000, required=True), Option("height", "int", "Height (px)", 100, min=1, max=100000, required=True)),
       related=("resize-image", "image-dimensions")),
    _t(slug="rotate-image", category="image", name="Rotate image", short="Rotate or flip images.",
       mode="job", processor="image_rotate", accepts=tuple(IMAGES), extensions=(".jpg", ".jpeg", ".png", ".webp"), max_files=20,
       options=(Option("angle", "select", "Rotation", "90", (("90", "90° clockwise"), ("180", "180°"), ("270", "90° anticlockwise"), ("flip_h", "Flip horizontal"), ("flip_v", "Flip vertical"))),),
       related=("crop-image",)),
    _t(slug="convert-image", category="image", name="Convert image", short="Convert any image (incl. HEIC, AVIF, TIFF) to JPG, PNG or WebP; batch up to 20 files.",
       mode="job", processor="image_convert", accepts=tuple(IMAGES), extensions=ANY_IMAGE_EXT, max_files=20, popular=True,
       options=(Option("format", "select", "Output format", "png", _IMG_FORMATS),), related=("jpg-to-png", "png-to-jpg", "webp-converter"),
       keywords=("batch image conversion",)),
    _t(slug="jpg-to-png", category="image", name="JPG to PNG", short="Convert JPG photos to lossless PNG.",
       mode="job", processor="image_convert", accepts=("image/jpeg",), extensions=(".jpg", ".jpeg"), max_files=20, preset={"format": "png"},
       related=("png-to-jpg", "convert-image")),
    _t(slug="png-to-jpg", category="image", name="PNG to JPG", short="Convert PNG images to smaller JPG files.",
       mode="job", processor="image_convert", accepts=("image/png",), extensions=(".png",), max_files=20, preset={"format": "jpeg"},
       related=("jpg-to-png", "compress-image")),
    _t(slug="webp-converter", category="image", name="WebP converter", short="Convert images to or from WebP.",
       mode="job", processor="image_convert", accepts=tuple(IMAGES), extensions=(".jpg", ".jpeg", ".png", ".webp"), max_files=20,
       options=(Option("format", "select", "Output format", "webp", _IMG_FORMATS),), related=("convert-image",)),
    _t(slug="remove-background", category="image", name="Remove image background", short="Cut out the main subject of a photo and get it on a transparent, white or coloured background.",
       mode="job", processor="image_remove_bg", accepts=tuple(IMAGES), extensions=ANY_IMAGE_EXT, max_files=10, popular=True,
       options=(Option("background", "select", "New background", "transparent", (("transparent", "Transparent (PNG)"), ("white", "White"), ("colour", "A colour I choose"))),
                Option("colour", "text", "Colour", "#1e90ff", max=7, show_if=("background", "colour"), help="As #RRGGBB, for example #1e90ff."),
                Option("crop", "bool", "Crop to the subject", False)),
       faqs=(("How does it work?", "An AI model trained to find the main subject runs on our own server, in the same isolated worker as the other tools. Your photo isn't sent to any other service and is deleted with the job."),
             ("What works best?", "A clear subject, such as a person, product or animal, that stands out from the background. Fine hair and see-through objects may keep a thin edge."),
             ("Which format do I get?", "PNG, which keeps the transparency. With a white or coloured background it's still PNG, ready to use.")),
       related=("crop-image", "resize-image", "add-text-to-image"), keywords=("remove background", "background remover", "transparent background", "passport photo white background")),
    _t(slug="add-text-to-image", category="image", name="Add text to image", short="Put text, a stamp such as APPROVED or a logo on a photo; move, turn and fade each one. Works in your browser.",
       mode="client",
       faqs=(("Is my image uploaded?", "No. The image opens in your browser and the new picture is made there."),
             ("Does it lower the quality?", "No. The download has the same size in pixels as your image. Choose PNG to keep every detail, or JPG for a smaller file."),
             ("Can I write in Hindi or another language?", "Yes. Text uses the fonts on your device, so any language your device can show will work. The handwriting fonts cover English letters only.")),
       related=("remove-background", "crop-image", "resize-image"), keywords=("add text to photo", "write on image", "stamp on image", "add logo to photo")),
    _t(slug="image-dimensions", category="image", name="Image dimensions", short="See an image's width, height, type and size instantly.",
       mode="client", related=("resize-image", "crop-image")),
    _t(slug="ico-generator", category="image", name="ICO file generator", short="Turn any image into a Windows .ico icon with all standard sizes.",
       mode="job", processor="ico_generate", accepts=tuple(IMAGES + SVG), extensions=ANY_IMAGE_EXT + (".svg",),
       options=(Option("sizes", "select", "Icon sizes", "all", (("all", "16 to 256 px (all standard sizes)"), ("small", "16, 32, 48 px"), ("large", "256 px only"))),
                Option("fit", "select", "Non-square images", "contain", (("contain", "Fit inside, transparent padding"), ("cover", "Crop to a centred square")))),
       related=("favicon-generator", "convert-image"), keywords=("png to ico", "jpg to ico", "icon converter")),
    _t(slug="favicon-generator", category="image", name="Favicon generator", short="Create a complete favicon set (ICO, PNGs, Apple touch icon, web manifest) from any image.",
       mode="job", processor="favicon_generate", accepts=tuple(IMAGES + SVG), extensions=ANY_IMAGE_EXT + (".svg",),
       options=(Option("fit", "select", "Non-square images", "contain", (("contain", "Fit inside, transparent padding"), ("cover", "Crop to a centred square"))),
                Option("background", "text", "Apple touch icon background", "#ffffff", max=7, help="Hex colour such as #ffffff. iPhones don't show transparency."),
                Option("app_name", "text", "Site name (for the web manifest)", "", max=60)),
       faqs=(("What do I get?", "A ZIP with favicon.ico (16/32/48 px), 16 and 32 px PNGs, a 180 px Apple touch icon, 192 and 512 px Android icons, site.webmanifest and the HTML tags to paste into your page's <head>."),),
       related=("ico-generator", "resize-image"), keywords=("favicon maker", "favicon from png", "apple touch icon")),
    _t(slug="image-to-pdf", same_as="images-to-pdf", category="image", name="Image to PDF", short="Put one or more images into a PDF.",
       mode="job", processor="images_to_pdf", accepts=tuple(IMAGES + SVG), extensions=ANY_IMAGE_EXT + (".svg",), max_files=20,
       options=(Option("page_size", "select", "Page size", "fit", (("fit", "Fit image"), ("a4", "A4"), ("letter", "Letter"))),),
       related=("pdf-to-images",)),
    # ------------------------------------------------------------ JSON
    _t(slug="json-formatter", category="json", name="JSON formatter & beautifier", short="Pretty-print JSON with your choice of indentation.",
       mode="client", popular=True, related=("json-validator", "json-minifier", "json-viewer"), keywords=("json beautifier", "pretty print json")),
    _t(slug="json-minifier", category="json", name="JSON minifier", short="Remove whitespace to make JSON compact.", mode="client", related=("json-formatter",)),
    _t(slug="json-validator", category="json", name="JSON validator", short="Check JSON syntax and see the exact error position.", mode="client", popular=True, related=("json-formatter",)),
    _t(slug="json-compare", category="json", name="JSON compare", short="Find the differences between two JSON documents.", mode="client", related=("text-compare",)),
    _t(slug="json-sort-keys", category="json", name="Sort JSON keys", short="Sort object keys alphabetically, recursively.", mode="client", related=("json-formatter",)),
    _t(slug="json-escape", category="json", name="JSON escape / unescape", short="Escape text into a JSON string literal, or reverse it.", mode="client", related=("html-escape",)),
    _t(slug="json-to-csv", category="json", name="JSON to CSV", short="Convert an array of JSON objects to CSV.", mode="client", related=("csv-to-json",)),
    _t(slug="csv-to-json", category="json", name="CSV to JSON", short="Convert CSV with a header row into JSON.", mode="client", related=("json-to-csv",)),
    _t(slug="json-to-xml", category="json", name="JSON to XML", short="Convert JSON into well-formed XML.", mode="client", related=("xml-to-json",)),
    _t(slug="json-viewer", category="json", name="JSON viewer", short="Explore JSON as a collapsible tree.", mode="client", related=("json-formatter",)),
    # ------------------------------------------------------------ XML
    _t(slug="xml-formatter", category="xml", name="XML formatter & beautifier", short="Indent and pretty-print XML.", mode="client", popular=True,
       related=("xml-validator", "xml-minifier"), keywords=("xml beautifier",)),
    _t(slug="xml-minifier", category="xml", name="XML minifier", short="Strip insignificant whitespace from XML.", mode="client", related=("xml-formatter",)),
    _t(slug="xml-validator", category="xml", name="XML validator", short="Check that XML is well-formed and see where it breaks.", mode="client", related=("xsd-validator",)),
    _t(slug="xml-to-json", category="xml", name="XML to JSON", short="Convert XML into JSON.", mode="client", related=("json-to-xml",)),
    _t(slug="xml-compare", category="xml", name="XML compare", short="Compare two XML documents after normalising formatting.", mode="client", related=("text-compare",)),
    _t(slug="xml-escape", category="xml", name="XML escape / unescape", short="Escape or unescape XML special characters.", mode="client", related=("html-escape",)),
    _t(slug="xml-viewer", category="xml", name="XML viewer", short="Explore XML as a collapsible tree with attributes, counts and search.", mode="client",
       related=("xml-formatter", "xpath-query"), keywords=("xml tree viewer", "view xml online")),
    _t(slug="xpath-query", category="xml", name="XPath query", short="Run XPath 1.0 expressions against XML.", mode="client", related=("xml-formatter",)),
    _t(slug="xsd-validator", category="xml", name="XSD validator", short="Validate XML against an XML Schema (XSD).", mode="api",
       faqs=(("Are external schemas or entities loaded?", "No. External entities, DTDs, network access and xs:import/xs:include of remote files are disabled for security."),
             ("Is my XML stored?", "No. It is validated in memory and discarded immediately.")),
       related=("xml-validator",)),
    # ------------------------------------------------------------ Converters
    _t(slug="word-to-pdf", category="convert", name="Word to PDF", short="Convert DOCX, DOC, ODT and RTF documents to PDF that looks the same on every device.",
       mode="job", processor="office_to_pdf", accepts=tuple(DOCX), extensions=(".docx", ".doc", ".odt", ".rtf"), popular=True,
       related=("pdf-to-word", "excel-to-pdf")),
    _t(slug="excel-to-pdf", category="convert", name="Excel to PDF", short="Convert XLSX, XLS and ODS spreadsheets to PDF.",
       mode="job", processor="office_to_pdf", accepts=tuple(XLSX), extensions=(".xlsx", ".xls", ".ods"), related=("pdf-to-excel",)),
    _t(slug="powerpoint-to-pdf", category="convert", name="PowerPoint to PDF", short="Convert PPTX, PPT and ODP presentations to PDF.",
       mode="job", processor="office_to_pdf", accepts=tuple(PPTX), extensions=(".pptx", ".ppt", ".odp"), related=("pdf-to-powerpoint",)),
    _t(slug="html-to-pdf", category="convert", name="HTML to PDF", short="Convert an HTML file into a PDF, with its CSS styling and print rules.",
       mode="job", processor="html_to_pdf", accepts=tuple(HTML), extensions=(".html", ".htm"),
       options=(Option("page_size", "select", "Page size", "a4", tuple(c for c in PAPER_CHOICES if c[0] != "custom")),
                Option("orientation", "select", "Orientation", "portrait", (("portrait", "Portrait"), ("landscape", "Landscape"))),
                Option("margin_mm", "int", "Margin (mm)", 15, min=0, max=50)),
       faqs=(("Are images and stylesheets loaded?", "Only what is inside the file: inline <style> and images embedded as data: URIs. Nothing is fetched from your computer or the internet, and JavaScript is not run. To convert a live page, use Web page to PDF."),
             ("Do my page's own print styles win?", "Yes. CSS @page rules and print styles in the file take priority over the page size chosen here.")),
       related=("weblink-to-pdf", "word-to-pdf"), keywords=("html file to pdf", "convert html to pdf")),
    _t(slug="weblink-to-pdf", category="convert", name="Web page to PDF", short="Save a web page (link) as a PDF. Works best for articles and other pages that don't need JavaScript.",
       mode="job", processor="web_to_pdf", input="url", accepts=("application/zip",),
       options=(Option("page_size", "select", "Page size", "a4", tuple(c for c in PAPER_CHOICES if c[0] != "custom")),
                Option("orientation", "select", "Orientation", "portrait", (("portrait", "Portrait"), ("landscape", "Landscape"))),
                Option("margin_mm", "int", "Margin (mm)", 12, min=0, max=50)),
       faqs=(("Why does a page look incomplete?", "KnowledgeCrate downloads the page's HTML, stylesheets and images, but does not run JavaScript. Pages that build their content with scripts, or that need a login, can come out empty or partial."),
             ("Why do I need an account?", "The server fetches the page for you. Requiring a verified account and a daily limit keeps the service from being misused to hammer other websites."),
             ("Which links are refused?", "Only public http(s) websites on the standard ports. Private, local and internal network addresses are always refused.")),
       related=("html-to-pdf",), keywords=("url to pdf", "website to pdf", "save webpage as pdf", "link to pdf")),
    _t(slug="text-to-pdf", category="convert", name="Text to PDF", short="Turn a plain-text file into a clean A4 PDF.",
       mode="job", processor="text_to_pdf", accepts=tuple(TEXT), extensions=(".txt",), related=("word-to-pdf",)),
    # ------------------------------------------------------------ Developer
    _t(slug="base64-encoder", category="developer", name="Base64 encode / decode", short="Encode text to Base64 or decode it back (UTF-8).", mode="client", popular=True, related=("url-encoder",)),
    _t(slug="url-encoder", category="developer", name="URL encode / decode", short="Percent-encode or decode URL components.", mode="client", related=("base64-encoder",)),
    _t(slug="html-escape", category="developer", name="HTML escape / unescape", short="Escape HTML special characters or reverse it.", mode="client", related=("xml-escape",)),
    _t(slug="uuid-generator", category="developer", name="UUID generator", short="Generate random version 4 UUIDs in bulk.", mode="client", related=("hash-generator",)),
    _t(slug="hash-generator", category="developer", name="Hash generator", short="SHA-1, SHA-256, SHA-384 and SHA-512 hashes of text.", mode="client", related=("base64-encoder",)),
    _t(slug="timestamp-converter", category="developer", name="Timestamp converter", short="Convert Unix timestamps to dates and back (UTC and IST).", mode="client", related=("uuid-generator",)),
    # ------------------------------------------------------------ QR & barcodes
    _t(slug="qr-code-generator", category="codes", name="QR code generator", short="QR codes for links, text, Wi-Fi, contact cards, email, phone and UPI payments. PNG or SVG.",
       mode="client", popular=True, related=("secure-qr-code", "barcode-generator"), keywords=("qr code maker", "wifi qr code", "upi qr code", "vcard qr")),
    _t(slug="secure-qr-code", category="codes", name="Password-protected QR code", short="A QR code whose message can only be read with a password. Encrypted on your device; nothing is stored.",
       mode="client", related=("qr-code-generator",), keywords=("secure qr code", "encrypted qr code", "qr code with password"),
       faqs=(("How does it work?", "Your message is encrypted in your browser (AES-256-GCM, key from your password with PBKDF2, 600,000 rounds) and the encrypted text is put inside the QR code as a knowledgecrate.in link. Scanning it opens a page that asks for the password and decrypts on the phone. The encrypted part is after the # in the link, so it is never sent to the server, and nothing is stored."),
             ("How strong is it?", "As strong as the password. Anyone with the QR code can try passwords offline, so use a long one (four or more random words) and share it separately."),
             ("Does it need KnowledgeCrate to open?", "Yes: the scanner opens knowledgecrate.in/q to decrypt. Keep that in mind for codes that must work for many years."))),
    _t(slug="barcode-generator", category="codes", name="Barcode generator", short="1D barcodes: Code 128, Code 39, EAN-13, EAN-8, UPC-A, ITF-14, Codabar, MSI and more. PNG or SVG.",
       mode="client", related=("qr-code-generator",), keywords=("ean 13 generator", "code 128 barcode", "upc barcode", "1d barcode")),
    # ------------------------------------------------------------ Calculators
    _t(slug="unit-converter", category="calculators", name="Unit converter", short="Length, area, volume, weight, temperature, speed and data units, including Indian units.",
       mode="client", popular=True, related=("cbm-calculator", "currency-converter"), keywords=("mm to cm", "cm to inch", "feet to metre", "kg to lbs", "sq ft to sq m")),
    _t(slug="cbm-calculator", category="calculators", name="Area, CBM & CFT calculator", short="Area of a floor or plot, and CBM/CFT volume and courier volumetric weight for boxes and shipments.",
       mode="client", related=("unit-converter",), keywords=("cbm calculator", "cft calculator", "volumetric weight", "carton volume", "area calculator")),
    _t(slug="currency-converter", category="calculators", name="Currency converter", short="Convert between about 30 currencies, including INR, at the European Central Bank's daily reference rates.",
       mode="client", related=("unit-converter",), keywords=("inr to usd", "usd to inr", "exchange rate"),
       faqs=(("Where do the rates come from?", "The European Central Bank's euro foreign exchange reference rates, published once each working day around 16:00 CET. They are for information only, not the rate your bank or card will give you."),)),
    # ------------------------------------------------------------ Archive & text
    _t(slug="create-zip", category="archive", name="Create ZIP", short="Bundle up to 20 files into a ZIP archive.",
       mode="job", processor="zip_create", accepts=tuple(ANY_UPLOAD), max_files=20, related=("extract-zip",)),
    _t(slug="extract-zip", category="archive", name="Extract ZIP", short="Safely extract files from a ZIP archive and download them.",
       mode="job", processor="zip_extract", accepts=tuple(ZIP), extensions=(".zip",),
       faqs=(("Are there limits?", "Up to 200 entries and 200 MB uncompressed. Nested archives are not expanded and suspicious archives are rejected."),),
       related=("create-zip", "extract-7z", "extract-rar"), keywords=("unzip", "open zip file")),
    _t(slug="extract-7z", category="archive", name="Extract 7z", short="Safely extract files from a 7-Zip (.7z) archive and download them.",
       mode="job", processor="archive_extract", accepts=tuple(SEVEN_Z), extensions=(".7z",),
       faqs=(("Are there limits?", "Up to 200 files and 200 MB unpacked. Folders are flattened into file names, links are skipped and nested archives are not expanded."),
             ("Can I open a password-protected 7z?", "Not yet. Encrypted archives are refused rather than guessed at.")),
       related=("extract-rar", "extract-zip"), keywords=("open 7z file", "7zip extractor", "unzip 7z")),
    _t(slug="extract-rar", category="archive", name="Extract RAR", short="Safely extract files from a RAR archive (RAR4 and RAR5) and download them.",
       mode="job", processor="archive_extract", accepts=tuple(RAR), extensions=(".rar",),
       faqs=(("Are there limits?", "Up to 200 files and 200 MB unpacked. Folders are flattened into file names, links are skipped and nested archives are not expanded."),
             ("Are multi-part or password-protected RAR files supported?", "No. Upload a single-part archive without a password. Encrypted archives are refused rather than guessed at.")),
       related=("extract-7z", "extract-zip"), keywords=("open rar file", "rar extractor", "unrar online")),
    _t(slug="text-compare", category="archive", name="Text compare", short="Compare two texts line by line and highlight changes.", mode="client", popular=True, related=("json-compare", "xml-compare")),
    _t(slug="word-counter", category="archive", name="Word & character counter", short="Count words, characters, lines and reading time.", mode="client", related=("case-converter",), keywords=("character counter",)),
    _t(slug="line-sorter", category="archive", name="Sort lines", short="Sort lines alphabetically, numerically or in reverse.", mode="client", related=("remove-duplicate-lines",)),
    _t(slug="remove-duplicate-lines", category="archive", name="Remove duplicate lines", short="Delete repeated lines while keeping order.", mode="client", related=("line-sorter",)),
    _t(slug="case-converter", category="archive", name="Text case converter", short="UPPER, lower, Title, sentence, camelCase, snake_case and more.", mode="client", related=("word-counter",)),
]

TOOLS_BY_SLUG: dict[str, ToolDef] = {t.slug: t for t in TOOLS}
assert len(TOOLS_BY_SLUG) == len(TOOLS), "duplicate tool slug"
