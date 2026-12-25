"""Search titles and descriptions for tool pages (without the site name, which is added after "|").

Tools not listed get "<name> – Free Online, No Sign-up" and their short line as the description.
Write for what people type into a search box; no tool or library names they won't know.
"""
from __future__ import annotations

SEO: dict[str, tuple[str, str]] = {
    "merge-pdf": ("Merge PDF – Combine PDF Files in Any Order, Free, No Sign-up",
                  "Join several PDFs into one and put the pages in the order you want. Free, no sign-up, files deleted after an hour."),
    "split-pdf": ("Split PDF – Separate Pages or Ranges, Free, No Sign-up",
                  "Cut a PDF into single pages or ranges like 1-3 and 4-10, downloaded as a ZIP. Free, no sign-up."),
    "compress-pdf": ("Compress PDF – Reduce PDF Size to 100 KB or 200 KB, Free",
                     "Make a PDF smaller for email or upload forms: pick a strength or type an exact size in KB. Free, no sign-up, deleted after an hour."),
    "sign-pdf": ("Sign PDF – Draw, Type or Upload Your Signature, Free",
                 "Put your signature, a date or text on any page of a PDF, right in your browser. Nothing is uploaded. Free, no sign-up."),
    "pdf-to-images": ("PDF to JPG – Save PDF Pages as Images, Free, No Sign-up",
                      "Turn every page of a PDF into a JPG or PNG picture at the resolution you choose. Free, no sign-up."),
    "images-to-pdf": ("JPG to PDF – Put Photos and Scans into One PDF, Free",
                      "Combine photos or scanned pages into a single PDF, in your order, on A4, Letter or the picture's own size. Free, no sign-up."),
    "pdf-to-word": ("PDF to Word – Convert PDF to Editable DOCX, Free",
                    "Get the text and paragraphs of a PDF into a Word document you can edit. Free, no sign-up, files deleted after an hour."),
    "word-to-pdf": ("Word to PDF – Convert DOCX and DOC to PDF, Free",
                    "Turn Word, ODT or RTF documents into a PDF that looks the same everywhere. Free, no sign-up."),
    "ocr-pdf": ("OCR PDF – Make Scanned PDFs Searchable, Hindi and English",
                "Recognise the text in scanned PDFs so you can search and copy it: English, Hindi, Bengali, Tamil, Telugu and more. Free."),
    "resize-image": ("Resize Image – Change Photo Size in Pixels or Percent, Free",
                     "Make pictures smaller or larger by width, height or percentage, keeping their shape. JPG, PNG, WebP. Free, no sign-up."),
    "compress-image": ("Compress Image – Reduce JPG and PNG Size to Any KB, Free",
                       "Shrink photos by quality, or to an exact size such as 20, 50 or 100 KB for application forms. Free, no sign-up."),
    "convert-image": ("Image Converter – HEIC, WebP, PNG to JPG and More, Free",
                      "Convert pictures between JPG, PNG and WebP, including iPhone HEIC photos. Free, no sign-up."),
    "remove-background": ("Remove Background from Image – Transparent PNG, Free",
                          "Cut the person or product out of a photo and get a transparent, white or coloured background. Free, no sign-up."),
    "exam-photo-signature": ("Photo and Signature Resizer for Exam Forms – Exact cm and KB",
                             "Resize your photo or signature to the size in cm and the KB range an exam form asks for, such as 10–20 KB. Free."),
    "json-formatter": ("JSON Formatter and Beautifier – Indent JSON Online",
                       "Make JSON readable with proper indentation and spot errors, right in your browser. Nothing is uploaded."),
    "json-validator": ("JSON Validator – Check JSON and Find the Error Line",
                       "Paste JSON and see at once whether it is valid, with the line and column of the first error. Runs in your browser."),
    "xml-formatter": ("XML Formatter – Indent and Beautify XML Online",
                      "Format XML with clean indentation and check that it is well formed, in your browser. Nothing is uploaded."),
    "base64-encoder": ("Base64 Encode and Decode Online – Free, in Your Browser",
                       "Convert text to Base64 and back, in your browser. Handles Unicode such as Hindi correctly."),
    "qr-code-generator": ("QR Code Generator – Free, No Sign-up, No Expiry",
                          "Make a QR code for a link, text, Wi-Fi or UPI and download it as PNG or SVG. It never expires."),
    "unit-converter": ("Unit Converter – Length, Weight, Area, Temperature and More",
                       "Convert between metric, imperial and Indian units such as gaj, guntha and cent. Free, in your browser."),
    "text-compare": ("Text Compare – Find the Difference Between Two Texts",
                     "Paste two versions and see what was added, removed or changed, line by line. Runs in your browser."),
}


def title_for(slug: str, name: str) -> str:
    return SEO[slug][0] if slug in SEO else f"{name} – Free Online, No Sign-up"


def description_for(slug: str, short: str) -> str:
    return SEO[slug][1] if slug in SEO else short


# Category pages: search title, description, a few paragraphs on choosing a tool, and (for long lists) groups.
# Every sentence must stay true of the tools in that category.
CATEGORY_TEXT: dict[str, dict] = {
    "pdf": {
        "title": "PDF Tools – Merge, Split, Compress, Sign and Convert",
        "description": "25 PDF tools: merge, split, compress to a size in KB, sign, protect, OCR and convert to Word or images. Free, no sign-up.",
        "intro": [
            "Most PDF jobs fall into four kinds: putting pages in order, changing what is on them, locking or unlocking the file, "
            "and turning it into something else. The tools below are grouped that way.",
            "For an upload form with a size limit, start with Compress PDF and type the limit in KB. If a scanned PDF will not "
            "let you search or copy text, run OCR PDF first; PDF to Word gives better results on a PDF that has real text.",
            "Files go to our own server for processing and are deleted 60 minutes later, or straight away when you press Delete. "
            "Sign PDF is the exception: it runs entirely in your browser, so the document never leaves your device.",
        ],
        "groups": [
            ("Pages: combine, split and arrange", ["merge-pdf", "split-pdf", "extract-pages", "delete-pages", "rearrange-pages",
                                                   "insert-pages", "rotate-pdf", "resize-pdf"]),
            ("Edit, sign and mark", ["sign-pdf", "stamp-pdf", "watermark-pdf", "page-numbers-pdf", "redact-pdf"]),
            ("Size and security", ["compress-pdf", "protect-pdf", "unlock-pdf"]),
            ("Convert and read text", ["pdf-to-word", "pdf-to-excel", "pdf-to-powerpoint", "pdf-to-images", "pdf-to-text", "ocr-pdf",
                                       "images-to-pdf", "jpg-to-pdf", "png-to-pdf"]),
        ],
    },
    "image": {
        "title": "Image Tools – Resize, Compress to KB, Crop, Convert",
        "description": "Resize and compress photos to an exact KB size, crop, convert HEIC or WebP to JPG, remove backgrounds. Free, no sign-up.",
        "intro": [
            "Application forms usually ask for two things at once: a size in pixels or centimetres, and a file size in KB. "
            "Resize or crop first to get the shape right, then compress to the KB limit. For exam photos and signatures, "
            "the exam form resizer does both in one step.",
            "Convert image opens iPhone HEIC pictures and saves them as JPG, PNG or WebP. Remove background gives you a transparent "
            "PNG, or a white one for documents that need it.",
            "Add text to image and Image dimensions work inside your browser; the others process files on our server and delete them after 60 minutes.",
        ],
        "groups": [
            ("Size for forms and upload limits", ["resize-image", "compress-image", "exam-photo-signature", "crop-image", "image-dimensions"]),
            ("Convert formats", ["convert-image", "jpg-to-png", "png-to-jpg", "webp-converter", "image-to-pdf", "ico-generator", "favicon-generator"]),
            ("Edit", ["remove-background", "add-text-to-image", "rotate-image"]),
        ],
    },
    "json": {
        "title": "JSON Tools – Format, Validate, Compare and Convert",
        "description": "Format, validate, minify, compare and convert JSON to CSV or XML. Every JSON tool runs in your browser; nothing is uploaded.",
        "intro": [
            "Every JSON tool here runs in your browser, so you can paste API responses or configuration that you would rather not send anywhere.",
            "If a file will not load somewhere, the validator points to the line and column of the first mistake. The compare tool "
            "ignores key order and spacing and shows only what really changed.",
        ],
    },
    "xml": {
        "title": "XML Tools – Format, Validate, XPath and Convert XML Online",
        "description": "Format, minify, compare and convert XML, run XPath queries and validate against an XSD schema. Free, no sign-up.",
        "intro": [
            "The formatter, validator, viewer, compare and XPath tools run in your browser. XSD validation runs on our server, "
            "with external entities and network access switched off, and nothing is kept.",
            "Use the validator to find where a document stops being well formed, and the XSD validator to check that it also "
            "follows a schema, such as one for an e-invoice or a data feed.",
        ],
    },
    "convert": {
        "title": "Convert to PDF – Word, Excel, PowerPoint, HTML and Web Pages",
        "description": "Turn Word, Excel and PowerPoint files, HTML, plain text or a web page link into PDF. Free, no sign-up.",
        "intro": [
            "Office files are converted with the fonts installed on our server. A document that uses an unusual font may come out with a "
            "similar-looking one; embedding fonts when you save from Word avoids that.",
            "Web page to PDF works best for articles and other pages that show their content without JavaScript. For spreadsheets, "
            "set the print area in Excel first if you only need part of a sheet.",
        ],
    },
    "developer": {
        "title": "Developer Tools – Base64, URL Encode, Hash, UUID",
        "description": "Encode and decode Base64, URLs and HTML, generate UUIDs and hashes, convert Unix timestamps. Runs in your browser.",
        "intro": [
            "Small converters for everyday programming jobs. All of them run in your browser, so tokens and test data stay on your machine.",
            "Base64 and URL encoding are not encryption: anyone can reverse them. For checking that a file has not changed, compare its SHA-256 hash.",
        ],
    },
    "archive": {
        "title": "ZIP and Text Tools – Extract ZIP, 7z, RAR; Compare Text",
        "description": "Create ZIP files, extract ZIP, 7z and RAR archives safely, compare texts, count words and clean up lists. Free.",
        "intro": [
            "Archives are opened in an isolated worker that checks file names and sizes, so a damaged or booby-trapped archive "
            "cannot write outside its folder or fill the disk.",
            "The text tools, from word counting to removing duplicate lines, run in your browser and handle Hindi and other scripts.",
        ],
    },
    "codes": {
        "title": "QR Code and Barcode Generator – Free, No Sign-up",
        "description": "Make QR codes for links, Wi-Fi and UPI, password-protected QR codes and barcodes. Download as PNG or SVG.",
        "intro": [
            "Codes are drawn in your browser and do not depend on our server once printed: a plain QR code keeps working even if this site is gone.",
            "Use SVG for print, since it stays sharp at any size, and test the code with your phone before printing many copies.",
        ],
    },
    "calculators": {
        "title": "Unit Converter and Calculators – Area, CBM, CFT and Currency",
        "description": "Convert units including gaj and guntha, work out CBM and CFT for shipping, and convert currencies. Free.",
        "intro": [
            "The unit converter covers metric, imperial and common Indian units. Local land units such as bigha differ from state "
            "to state, so they are left out rather than given a single value that may be wrong where you are.",
            "The CBM calculator gives volume in cubic metres and cubic feet for cartons and shipments.",
        ],
    },
}


def category_text(slug: str, name: str, description: str) -> dict:
    """An admin's rename or new description (name/description differ from the code's) wins over the written title."""
    from app.tools.registry import CATEGORIES

    code = next((c for c in CATEGORIES if c["slug"] == slug), None)
    t = dict(CATEGORY_TEXT.get(slug, {}))
    if code is None or name != code["name"]:
        t.pop("title", None)
    if code is None or description != code["description"]:
        t.pop("description", None)
    return {"title": t.get("title", f"{name} – Free Online Tools, No Sign-up"), "seo_description": t.get("description", description),
            "intro": t.get("intro", []), "groups": [{"name": g, "tools": s} for g, s in t.get("groups", [])]}
