"""Pages for specific needs ("compress image to 20 KB", "SSC signature"): a tool opened with preset
settings, with its own title, steps, advice and questions. The job still runs as the parent tool.

Rules for exam pages: every limit quoted must come from the official notice, named with its date and
link, and the date we last checked it (`checked`). Recheck when a new notice comes out.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.tools.registry import TOOLS_BY_SLUG


@dataclass(frozen=True)
class Source:
    text: str  # what the notice says, quoted or closely paraphrased
    title: str  # notice name and date
    url: str


@dataclass(frozen=True)
class Preset:
    slug: str
    tool: str  # parent tool slug: its processor, options and limits
    name: str  # page heading
    title: str  # search title, used exactly as written (no site name added), at most 60 characters
    description: str  # meta description
    intro: str
    defaults: dict
    steps: tuple[str, ...]
    advice: tuple[str, ...]
    faqs: tuple[tuple[str, str], ...]
    sources: tuple[Source, ...] = ()
    checked: str = ""  # ISO date the sources were last read
    keywords: tuple[str, ...] = field(default=())

    @property
    def parent(self):
        return TOOLS_BY_SLUG[self.tool]

    @property
    def path(self) -> str:
        return f"/{self.parent.category}/{self.slug}"

    def public(self) -> dict:
        p = self.parent
        return {
            "slug": self.slug, "tool": self.tool, "category": p.category, "path": self.path, "name": self.name,
            "title": self.title, "description": self.description, "intro": self.intro, "defaults": dict(self.defaults),
            "steps": list(self.steps), "advice": list(self.advice), "faqs": [{"q": q, "a": a} for q, a in self.faqs],
            "sources": [{"text": s.text, "title": s.title, "url": s.url} for s in self.sources], "checked": self.checked,
            "keywords": list(self.keywords),
        }


SSC_CGL_2026 = "https://ssc.gov.in/api/attachment/uploads/masterData/NoticeBoards/Notice_of_adv_cgl_2026.pdf"
SSC_STENO_2026 = "https://ssc.gov.in/api/attachment/uploads/masterData/NoticeBoards/Notice_of_adv_steno_2026.pdf"

PRESETS: tuple[Preset, ...] = (
    Preset(
        slug="compress-image-to-20kb", tool="compress-image", name="Compress image to 20 KB",
        title="Compress Image to 20 KB – JPG Under 20 KB, Free, No Sign-up",
        description="Get a photo or scan under 20 KB for an online application form. Highest quality that fits, saved as JPG, deleted after an hour.",
        intro="Get a photo or scanned document under 20 KB for an application form. The size is already set to 20 KB; change the number if your form asks for something else.",
        defaults={"mode": "target", "target_kb": 20, "as_jpg": True},
        steps=("Add the picture, or up to 20 of them; each one is brought under the limit on its own.",
               "Leave the target at 20 KB, or type the limit printed on your form.",
               "Download the JPG and read the note under the result: it says whether the width and height had to come down too."),
        advice=("20 KB is very small. A phone photo is usually 2 to 5 MB, a hundred times more, so most photos also lose width and height on the way down. Crop away everything the form doesn't need first (around your face, the signature or the document) and what's left stays sharper.",
                "Many forms give pixel or centimetre sizes as well as a KB limit. If yours does, use the Photo & signature resizer, which sets both at once and can also keep a file above a minimum such as 10 KB.",
                "Scans of printed pages survive 20 KB better in black and white. Scan in greyscale if your scanner app offers it."),
        faqs=(("Why does my photo look soft after compressing to 20 KB?", "At 20 KB there is room for roughly a passport-photo-sized picture. If the result is blurry, crop closer before compressing so the space goes to the part that matters, or check whether the form really asks for 20 KB and not 20 to 50 KB."),
              ("Can I do several pictures at once?", "Yes, up to 20. Each picture is brought under 20 KB separately and you download them together as a ZIP."),
              ("My picture is a PNG. Does that work?", "Yes. It is saved as a JPG by default, because most forms want JPG and a JPG is far smaller for photos. Switch off \"Save as JPG\" to keep a PNG; at 20 KB a PNG keeps fewer colours and usually comes out smaller in size.")),
        keywords=("20kb", "reduce photo size", "jpg under 20 kb"),
    ),
    Preset(
        slug="ssc-signature-resize", tool="exam-photo-signature", name="Signature resizer for SSC forms",
        title="SSC Signature Resize – 10 to 20 KB JPG, 6.0 × 2.0 cm, Free",
        description="Make your signature a 10–20 KB JPG of about 6.0 × 2.0 cm, the size given in the Staff Selection Commission's 2026 notices. Free, no sign-up.",
        intro="Turn a photo of your signature into a JPG of 10 to 20 KB and about 6.0 × 2.0 cm, the size the Staff Selection Commission's 2026 notices ask for.",
        defaults={"kind": "signature", "width_mm": 60, "height_mm": 20, "dpi": "300", "min_kb": 10, "max_kb": 20, "trim": True},
        steps=("Sign on plain white paper with a dark blue or black pen and take a photo of it in good light, straight from above.",
               "Add the photo here. The settings are already 60 × 20 mm, 300 dpi and 10 to 20 KB; the blank paper around your signature is cut away.",
               "Download the JPG and upload it in the signature field of the SSC application."),
        advice=("The 2026 notices say: “Candidates are required to upload the scanned signature in JPEG/JPG format (10 to 20 KB). Image dimension of the signature should be about 6.0 cm (width) x 2.0 cm (height).” They add that applications with blurred or miniature signatures will be rejected.",
                "The CGL 2026 notice also has an annexure that gives the signature as about 4.0 cm × 2.0 cm. Both figures say “about”. If the application page shows a size, follow it: for 4.0 cm type 40 mm as the width.",
                "In these notices the photograph is captured during the application itself (without a cap, mask or glasses), so you only need to prepare the signature here.",
                "Notices change from exam to exam. Read the notice for your exam on ssc.gov.in before you apply."),
        faqs=(("How many pixels is 6.0 × 2.0 cm?", "It depends on the resolution. This page saves the signature at 300 dpi, which makes it 709 × 236 pixels; the notices give the size in centimetres, not pixels."),
              ("Why was padding added to my file?", "The notices ask for at least 10 KB. A neat signature on white paper can come out smaller than that, so empty padding is added inside the file until it reaches 10 KB. The picture is the same and every viewer ignores the padding."),
              ("The site says my signature is unclear. What should I change?", "Take a new photo: dark pen, white paper, daylight, phone held flat above the page, and the signature filling most of the frame. Don't photograph a signature you wrote small in a corner of a page."),
              ("Is this the official SSC tool?", "No. KnowledgeCrate is an independent site and is not connected with the Staff Selection Commission. The sizes on this page are taken from the Commission's published notices, linked below.")),
        sources=(Source("Para 9.6: signature JPEG/JPG, 10 to 20 KB, about 6.0 cm × 2.0 cm. An annexure gives about 4.0 cm × 2.0 cm.",
                        "SSC Combined Graduate Level Examination 2026 notice (21 May 2026)", SSC_CGL_2026),
                 Source("Para 9.9: signature JPEG/JPG, 10 to 20 KB, about 6.0 cm × 2.0 cm.",
                        "SSC Stenographer Grade C & D Examination 2026 notice (24 April 2026)", SSC_STENO_2026)),
        checked="2026-12-24",
        keywords=("ssc signature size", "ssc cgl signature", "signature 10 to 20 kb"),
    ),
    Preset(
        slug="compress-pdf-to-200kb", tool="compress-pdf", name="Compress PDF to 200 KB",
        title="Compress PDF to 200 KB or 100 KB – Free, No Sign-up",
        description="Shrink a PDF to 200 KB (or 100 KB, or any size you type) for upload forms. Keeps text sharp, lowers image quality step by step. No sign-up.",
        intro="Shrink a PDF to fit an upload limit such as 200 KB. The target is already set; type 100 or any other number if your form asks for less.",
        defaults={"level": "target", "target_kb": 200},
        steps=("Add your PDF.",
               "Leave the target at 200 KB or type your form's limit, for example 100 KB.",
               "Download the result and open it once to check that every page is still easy to read before you upload it."),
        advice=("What makes a PDF big is almost always pictures: scanned pages, photos and logos. Text costs very little. The tool lowers the resolution and quality of the pictures step by step and stops at the best-looking version that fits.",
                "Scanned documents are pictures of pages. A 5-page colour scan usually reaches 200 KB fine; a 30-page scan may not without becoming hard to read. Upload only the pages the form needs (Extract pages) or scan in black and white.",
                "If a PDF is mostly text and already small, it may not go much lower. You then get the smallest version that stays readable and a note saying how close it got.",
                "Password-protected PDFs have to be unlocked first."),
        faqs=(("Can I compress a PDF to 100 KB?", "Yes. Type 100 as the target. Whether it fits depends on what is inside: a few scanned pages usually do, a long scan or a brochure full of photos may not stay readable at that size."),
              ("Will the text get blurry?", "Real text (typed, not scanned) stays sharp, because only pictures are made smaller. In a scan everything is a picture, so very small targets make the text softer: open the result and check."),
              ("It didn't get under 200 KB. What now?", "Remove pages the form doesn't need, scan again in black and white or at a lower resolution, or split the document into parts if the form accepts several files.")),
        keywords=("pdf 200kb", "pdf 100kb", "reduce pdf size for upload"),
    ),
    Preset(
        slug="hindi-ocr-pdf", tool="ocr-pdf", name="Hindi OCR for PDF (हिंदी OCR)",
        title="Hindi OCR PDF – Make Scanned Hindi PDFs Searchable, Free",
        description="Turn a scanned Hindi PDF into one you can search and copy text from. Recognises Devanagari with English mixed in. Free, files deleted after an hour.",
        intro="Turn a scanned Hindi document into a PDF you can search and copy text from. Hindi is already selected, with English for the words in between. स्कैन की गई हिंदी PDF को खोजने और टेक्स्ट कॉपी करने लायक बनाएँ।",
        defaults={"language": "hin", "with_english": True},
        steps=("Add the scanned PDF (up to 30 pages).",
               "Hindi is selected. If the document has no English at all, switch English off for a slightly faster and cleaner result.",
               "Download the PDF. It looks the same as before, but you can now search it and select the text."),
        advice=("Scan at 300 dpi, straight and in good light. Devanagari matras and half letters are small, and a blurry or tilted scan is the main cause of wrong words.",
                "Printed Hindi is recognised well. Handwriting is not: OCR is meant for printed or typed pages.",
                "The text is added as an invisible layer behind the page image, so the page looks exactly the same. Always check names and numbers you copy from it.",
                "For a Word file instead of a searchable PDF, run OCR first and then PDF to Word on the result."),
        faqs=(("Does it work for Hindi mixed with English?", "Yes. Leave \"The document also contains English text\" on, and both scripts are recognised on the same page."),
              ("क्या यह हाथ से लिखी हिंदी पढ़ सकता है?", "नहीं। यह छपे या टाइप किए हुए पन्नों के लिए है। हाथ की लिखावट ठीक से नहीं पढ़ी जाती।"),
              ("Why are some words wrong?", "Usually because of the scan: small, blurred or tilted text, stamps over the words, or very light ink. Scan again at 300 dpi and straight, then run OCR again.")),
        keywords=("hindi ocr", "हिंदी ocr", "devanagari ocr pdf"),
    ),
)

PRESETS_BY_SLUG = {p.slug: p for p in PRESETS}
