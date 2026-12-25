# Tool Catalogue

Generated from `backend/app/tools/registry.py` (via `frontend/src/catalogue.json`). Every tool listed here is implemented and covered by tests. Admins can hide, feature or reorder tools but cannot add unimplemented ones.

**86 tools** in 9 categories, plus 4 pages for specific needs (presets, below).

## PDF tools (25)

| Tool | URL | Runs | Formats | Files |
|---|---|---|---|---|
| Merge PDF | `/pdf/merge-pdf` | Server job (worker) | .pdf | 2–20 |
| Split PDF | `/pdf/split-pdf` | Server job (worker) | .pdf | 1–1 |
| Compress PDF | `/pdf/compress-pdf` | Server job (worker) | .pdf | 1–1 |
| Extract pages | `/pdf/extract-pages` | Server job (worker) | .pdf | 1–1 |
| Delete pages | `/pdf/delete-pages` | Server job (worker) | .pdf | 1–1 |
| Rearrange pages | `/pdf/rearrange-pages` | Server job (worker) | .pdf | 1–1 |
| Insert pages | `/pdf/insert-pages` | Server job (worker) | .pdf | 2–2 |
| Rotate PDF | `/pdf/rotate-pdf` | Server job (worker) | .pdf | 1–1 |
| Resize PDF pages | `/pdf/resize-pdf` | Server job (worker) | .pdf | 1–1 |
| Add watermark to PDF | `/pdf/watermark-pdf` | Server job (worker) | .pdf .jpg .jpeg .png .webp .gif .bmp .tif .tiff .heic .heif .avif .ico .svg | 1–2 |
| Sign PDF | `/pdf/sign-pdf` | Browser (no upload) | .pdf (picture of a signature, not a certificate signature) | 1 |
| Stamp PDF | `/pdf/stamp-pdf` | Server job (worker) | .pdf | 1–1 |
| Redact PDF | `/pdf/redact-pdf` | Server job (worker) | .pdf (boxes drawn on the page previews, words, emails, phones, PAN/Aadhaar/card numbers) | 1–1 |
| Add page numbers to PDF | `/pdf/page-numbers-pdf` | Server job (worker) | .pdf | 1–1 |
| PDF to text | `/pdf/pdf-to-text` | Server job (worker) | .pdf | 1–1 |
| Protect PDF | `/pdf/protect-pdf` | Server job (worker) | .pdf | 1–1 |
| Unlock PDF | `/pdf/unlock-pdf` | Server job (worker) | .pdf | 1–1 |
| PDF to images | `/pdf/pdf-to-images` | Server job (worker) | .pdf | 1–1 |
| Images to PDF | `/pdf/images-to-pdf` | Server job (worker) | .jpg .jpeg .png .webp .gif .bmp .tif .tiff .heic .heif .avif .ico .svg | 1–20 |
| JPG to PDF | `/pdf/jpg-to-pdf` | Server job (worker) | .jpg .jpeg | 1–20 |
| PNG to PDF | `/pdf/png-to-pdf` | Server job (worker) | .png | 1–20 |
| OCR PDF | `/pdf/ocr-pdf` | Server job (worker) | .pdf; 18 languages (English + India top 10 + world top 10) | 1–1 |
| PDF to Word | `/pdf/pdf-to-word` | Server job (worker) | .pdf | 1–1 |
| PDF to Excel | `/pdf/pdf-to-excel` | Server job (worker) | .pdf | 1–1 |
| PDF to PowerPoint | `/pdf/pdf-to-powerpoint` | Server job (worker) | .pdf | 1–1 |

## Image tools (15)

| Tool | URL | Runs | Formats | Files |
|---|---|---|---|---|
| Resize image | `/image/resize-image` | Server job (worker) | .jpg .jpeg .png .webp | 1–20 |
| Compress image | `/image/compress-image` | Server job (worker) | .jpg .jpeg .png .webp | 1–20 |
| Photo & signature resizer for exam forms | `/image/exam-photo-signature` | Server job (worker) | .jpg .jpeg .png .webp | 1–1 |
| Crop image | `/image/crop-image` | Server job (worker) | .jpg .jpeg .png .webp | 1–1 |
| Rotate image | `/image/rotate-image` | Server job (worker) | .jpg .jpeg .png .webp | 1–20 |
| Convert image | `/image/convert-image` | Server job (worker) | .jpg .jpeg .png .webp .gif .bmp .tif .tiff .heic .heif .avif .ico | 1–20 |
| JPG to PNG | `/image/jpg-to-png` | Server job (worker) | .jpg .jpeg | 1–20 |
| PNG to JPG | `/image/png-to-jpg` | Server job (worker) | .png | 1–20 |
| WebP converter | `/image/webp-converter` | Server job (worker) | .jpg .jpeg .png .webp | 1–20 |
| Remove background | `/image/remove-background` | Server job (worker, IS-Net model on the CPU) | .jpg .jpeg .png .webp .gif .bmp .tif .tiff .heic .heif .avif .ico | 1–10 |
| Add text to image | `/image/add-text-to-image` | Browser (no upload) | .jpg .png .webp .gif .bmp | 1 |
| Image dimensions | `/image/image-dimensions` | Browser (no upload) | text / local files | — |
| ICO file generator | `/image/ico-generator` | Server job (worker) | .jpg .jpeg .png .webp .gif .bmp .tif .tiff .heic .heif .avif .ico .svg | 1–1 |
| Favicon generator | `/image/favicon-generator` | Server job (worker) | .jpg .jpeg .png .webp .gif .bmp .tif .tiff .heic .heif .avif .ico .svg | 1–1 |
| Image to PDF | `/image/image-to-pdf` | Server job (worker) | .jpg .jpeg .png .webp .gif .bmp .tif .tiff .heic .heif .avif .ico .svg | 1–20 |

## JSON tools (10)

| Tool | URL | Runs | Formats | Files |
|---|---|---|---|---|
| JSON formatter & beautifier | `/json/json-formatter` | Browser (no upload) | text / local files | — |
| JSON minifier | `/json/json-minifier` | Browser (no upload) | text / local files | — |
| JSON validator | `/json/json-validator` | Browser (no upload) | text / local files | — |
| JSON compare | `/json/json-compare` | Browser (no upload) | text / local files | — |
| Sort JSON keys | `/json/json-sort-keys` | Browser (no upload) | text / local files | — |
| JSON escape / unescape | `/json/json-escape` | Browser (no upload) | text / local files | — |
| JSON to CSV | `/json/json-to-csv` | Browser (no upload) | text / local files | — |
| CSV to JSON | `/json/csv-to-json` | Browser (no upload) | text / local files | — |
| JSON to XML | `/json/json-to-xml` | Browser (no upload) | text / local files | — |
| JSON viewer | `/json/json-viewer` | Browser (no upload) | text / local files | — |

## XML tools (9)

| Tool | URL | Runs | Formats | Files |
|---|---|---|---|---|
| XML formatter & beautifier | `/xml/xml-formatter` | Browser (no upload) | text / local files | — |
| XML minifier | `/xml/xml-minifier` | Browser (no upload) | text / local files | — |
| XML validator | `/xml/xml-validator` | Browser (no upload) | text / local files | — |
| XML to JSON | `/xml/xml-to-json` | Browser (no upload) | text / local files | — |
| XML compare | `/xml/xml-compare` | Browser (no upload) | text / local files | — |
| XML escape / unescape | `/xml/xml-escape` | Browser (no upload) | text / local files | — |
| XML viewer | `/xml/xml-viewer` | Browser (no upload) | text / local files | — |
| XPath query | `/xml/xpath-query` | Browser (no upload) | text / local files | — |
| XSD validator | `/xml/xsd-validator` | Server API (no storage) | text / local files | — |

## Converters (6)

| Tool | URL | Runs | Formats | Files |
|---|---|---|---|---|
| Word to PDF | `/convert/word-to-pdf` | Server job (worker) | .docx .doc .odt .rtf | 1–1 |
| Excel to PDF | `/convert/excel-to-pdf` | Server job (worker) | .xlsx .xls .ods | 1–1 |
| PowerPoint to PDF | `/convert/powerpoint-to-pdf` | Server job (worker) | .pptx .ppt .odp | 1–1 |
| HTML to PDF | `/convert/html-to-pdf` | Server job (worker) | .html .htm | 1–1 |
| Web page to PDF | `/convert/weblink-to-pdf` | API fetches the page, worker renders (verified users) | public http(s) web address | — |
| Text to PDF | `/convert/text-to-pdf` | Server job (worker) | .txt | 1–1 |

## Developer tools (6)

| Tool | URL | Runs | Formats | Files |
|---|---|---|---|---|
| Base64 encode / decode | `/developer/base64-encoder` | Browser (no upload) | text / local files | — |
| URL encode / decode | `/developer/url-encoder` | Browser (no upload) | text / local files | — |
| HTML escape / unescape | `/developer/html-escape` | Browser (no upload) | text / local files | — |
| UUID generator | `/developer/uuid-generator` | Browser (no upload) | text / local files | — |
| Hash generator | `/developer/hash-generator` | Browser (no upload) | text / local files | — |
| Timestamp converter | `/developer/timestamp-converter` | Browser (no upload) | text / local files | — |

## Archive & text (9)

| Tool | URL | Runs | Formats | Files |
|---|---|---|---|---|
| Create ZIP | `/archive/create-zip` | Server job (worker) |  | 1–20 |
| Extract ZIP | `/archive/extract-zip` | Server job (worker) | .zip | 1–1 |
| Extract 7z | `/archive/extract-7z` | Server job (worker) | .7z | 1–1 |
| Extract RAR | `/archive/extract-rar` | Server job (worker) | .rar | 1–1 |
| Text compare | `/archive/text-compare` | Browser (no upload) | text / local files | — |
| Word & character counter | `/archive/word-counter` | Browser (no upload) | text / local files | — |
| Sort lines | `/archive/line-sorter` | Browser (no upload) | text / local files | — |
| Remove duplicate lines | `/archive/remove-duplicate-lines` | Browser (no upload) | text / local files | — |
| Text case converter | `/archive/case-converter` | Browser (no upload) | text / local files | — |

## QR & barcode tools (3)

| Tool | URL | Runs | Formats | Files |
|---|---|---|---|---|
| QR code generator | `/codes/qr-code-generator` | Browser (no upload) | text / local files | — |
| Password-protected QR code | `/codes/secure-qr-code` | Browser (no upload) | text / local files | — |
| Barcode generator | `/codes/barcode-generator` | Browser (no upload) | text / local files | — |

## Calculators (3)

| Tool | URL | Runs | Formats | Files |
|---|---|---|---|---|
| Unit converter | `/calculators/unit-converter` | Browser (no upload) | text / local files | — |
| Area, CBM & CFT calculator | `/calculators/cbm-calculator` | Browser (no upload) | text / local files | — |
| Currency converter | `/calculators/currency-converter` | Browser (no upload) | text / local files | — |

## Pages for specific needs (presets)

Defined in `backend/app/tools/presets.py`. Each opens an existing tool with its own starting settings, steps, advice and questions; jobs still run as that tool, and the page disappears when the tool is hidden. They are not counted as tools.

| Page | URL | Opens | Starting settings |
|---|---|---|---|
| Compress image to 20 KB | `/image/compress-image-to-20kb` | Compress image | target 20 KB, saved as JPG |
| SSC signature resizer | `/image/ssc-signature-resize` | Photo & signature resizer | signature, 6.0 × 2.0 cm, 300 dpi, 10–20 KB (SSC notices, checked 24 Dec 2026) |
| Compress PDF to 200 KB | `/pdf/compress-pdf-to-200kb` | Compress PDF | target 200 KB |
| Hindi OCR PDF | `/pdf/hindi-ocr-pdf` | OCR PDF | Hindi with English |

## Spec items covered by an existing tool rather than a duplicate page

| Spec item | Covered by |
|---|---|
| JSON beautifier | JSON formatter & beautifier |
| XML beautifier | XML formatter & beautifier |
| Character counter | Word & character counter |
| Batch image conversion | Convert image (up to 20 files → ZIP) |
| Multiple images to PDF | Images to PDF |
| PDF pages to images (image category) | PDF to images |
| JSON/XML/CSV conversions (converter category) | JSON & XML categories |
| Text conversion | Text case converter |

## Not implemented (deliberately not advertised)

| Item | Reason |
|---|---|
| JavaScript-built web pages | Web page to PDF and HTML to PDF use WeasyPrint, which never runs scripts. Pages that draw their content with JavaScript come out empty or partial; a headless browser was not added (size, and a much larger attack surface). |
| Pages behind a login, private or local addresses | Refused by design (SSRF guard in `services/webfetch.py`). |
| Live market exchange rates | The currency converter uses the ECB's free daily reference rates; no paid rate API (spec: no mandatory paid APIs). |
| Other OCR languages | Each is one Debian `tesseract-ocr-<lang>` package in the worker Dockerfile plus an entry in `OCR_CHOICES`/`OCR_LANGUAGES` (a test checks they match). |
| Password-protected or multi-part 7z/RAR | Refused with a clear message; libarchive cannot decrypt them. |
| Google OAuth sign-in | Spec: optional and disabled until credentials exist. The `oauth_accounts` table is ready. |
| MD5 hashing | Cryptographically broken; SHA family offered instead. |
