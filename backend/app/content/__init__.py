"""Page text from the owner's content pack (seo_content.json, prepared 25 December 2026).

The JSON is kept exactly as delivered. What had to change after checking it against the code is applied
here on load, in CORRECTIONS: each names the exact text it replaces and fails loudly if that text is gone,
so a new pack that already fixes it shows up at once instead of being edited twice.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

RAW: dict[str, Any] = json.loads(Path(__file__).with_name("seo_content.json").read_text(encoding="utf-8"))

# Compress image has had a size-in-KB mode since 2026-12-25, so the pack's held text and guide are released.
TARGET_KB_LIVE = True
# Hindi pages go live only after a fluent Hindi reader has checked the text (pack, Part 0, step 4).
HINDI_REVIEWED = True
# The day the pack's text went into the code. Sitemap <lastmod> uses it only for pages whose main text it changed.
CONTENT_UPDATED = "2026-12-25"

# (path into the pack, old text, new text): found by checking the pack against the code on 2026-12-25.
# Tools put first on a guide's cards (owner, 2026-12-25)
GUIDE_TOOLS_FIRST: dict[str, list[str]] = {"compress-photo-signature-for-exam-forms": ["exam-photo-signature"]}

CORRECTIONS: list[tuple[tuple, str, str]] = [
    # Owner's titles (2026-12-25): the general compress pages target the general search; the 200 KB and 20 KB
    # preset pages keep the size searches.
    (("tools", "compress-pdf", "seo_title"), "Compress PDF to 100 KB, 200 KB or Any Size – Free",
     "Compress PDF Online – Reduce PDF File Size Free"),
    (("tools", "compress-image", "seo_title"), "Compress Image to 20 KB, 50 KB or Any Size – Free",
     "Compress Image Online – Reduce JPG, PNG, WebP Size"),
    # Owner (2026-12-25): the exam guide recommends the exam resizer first; the manual steps stay for pixel sizes.
    (("guides", "compress-photo-signature-for-exam-forms", "body_markdown"), "## Prepare the photo\n",
     "## The quickest way: one tool for both\n\n"
     "Open [Photo & signature resizer for exam forms](/image/exam-photo-signature). Choose Photo or Signature, type the "
     "width and height in mm and the smallest and largest size in KB from the notice (for a photo, drag the box over your "
     "face), and download the JPG. It crops, "
     "resizes and compresses in one go, and the note tells you the pixel size and KB of the result, so you can check "
     "them against the form.\n\n"
     "Use the steps below when the form gives the size in pixels instead, or when you want to do each part yourself.\n\n"
     "## Prepare the photo\n"),
    # The exam photo and signature resizer made it 86 tools.
    (("site_pages", "/tools", "seo_title"), "All 85 Free", "All 86 Free"),
    # Only the per-minute rate limit sends Retry-After; the daily limit says when it resets instead.
    (("guides", "convert-word-to-pdf-with-api", "body_markdown"),
     "- **Error 429.** You reached a limit. Read the `Retry-After` header and wait that long.",
     "- **Error 429.** You reached a limit. If the response has a `Retry-After` header, wait that long. "
     "The daily limit resets at midnight IST."),
]

# Hindi Compress image page, updated for the size-in-KB mode as the pack asks (for the Hindi reviewer to check too).
HINDI_COMPRESS_IMAGE = {
    "seo_title": "फ़ोटो का साइज़ कम करें – 20 KB, 50 KB या कोई भी साइज़",
    "seo_description": "फ़ॉर्म, ईमेल या वेबसाइट के लिए फ़ोटो छोटी करें। KB में साइज़ लिखें, जैसे 20 या 50, या क्वालिटी ख़ुद चुनें। "
                       "एक बार में 20 तक फ़ोटो।",
    "short": "फ़ोटो की फ़ाइल छोटी करें। जितने KB चाहिए उतने लिखें, या क्वालिटी ख़ुद चुनें।",
    "about": ["बड़ी फ़ोटो को फ़ॉर्म और ईमेल अक्सर नहीं लेते। फ़ॉर्म में KB की सीमा दी हो, तो वही सीमा लिखें। सीमा न हो, तो "
              "क्वालिटी से फ़ाइल हल्की करें; इसमें फ़ोटो की चौड़ाई और ऊँचाई नहीं बदलती।"],
    "faqs_first": [{"q": "फ़ोटो को 20 KB या 50 KB तक कैसे लाऊँ?",
                    "a": "\"Compress by\" में \"Target file size (KB)\" चुनें और सीमा लिखें। टूल पहले सबसे अच्छी क्वालिटी आज़माता है "
                         "और ज़रूरत हो तभी चौड़ाई-ऊँचाई घटाता है। नतीजे के नीचे लिखा नोट बताता है कि क्या हुआ।"}],
    "steps": ["20 तक फ़ोटो चुनें।",
              "\"Compress by\" में \"Quality\" रखें और 75 से शुरू करें। फ़ॉर्म में KB की सीमा हो, तो \"Target file size (KB)\" "
              "चुनें और वह सीमा लिखें, जैसे 20।",
              "\"Compress image\" दबाएँ, फ़ोटो साफ़ है या नहीं देखें और डाउनलोड करें।"],
}


def _locate(root: Any, path: tuple) -> tuple[Any, Any]:
    node = root
    for key in path[:-1]:
        if isinstance(key, str) and isinstance(node, list):  # guides are a list: find by slug
            node = next(g for g in node if g.get("slug") == key)
        else:
            node = node[key]
    return node, path[-1]


def _build() -> dict[str, Any]:
    c = copy.deepcopy(RAW)
    hold = c.pop("hold_until_target_kb_is_live")
    if TARGET_KB_LIVE:
        for slug, text in hold["tools"].items():
            c["tools"][slug] = {**c["tools"][slug], **text}
        for g in c["guides"]:
            if g["slug"] in hold["guides"]:
                g["publish"] = True
        h = c["hindi"]["compress-image"]
        h.update({k: v for k, v in HINDI_COMPRESS_IMAGE.items() if k != "faqs_first"})
        h["faqs"] = HINDI_COMPRESS_IMAGE["faqs_first"] + h["faqs"]
    for g in c["guides"]:  # tools added to a guide's cards, first
        g["tools"] = GUIDE_TOOLS_FIRST.get(g["slug"], []) + g["tools"]
    for path, old, new in CORRECTIONS:  # after the hold text is merged, so a correction can change it too
        parent, key = _locate(c, path)
        if old not in parent[key]:
            raise RuntimeError(f"content correction no longer applies at {path}: {old[:50]!r}")
        parent[key] = parent[key].replace(old, new)
    return c


CONTENT = _build()
TOOLS: dict[str, dict] = CONTENT["tools"]
CATEGORIES: dict[str, dict] = CONTENT["categories"]
SITE_PAGES: dict[str, dict] = CONTENT["site_pages"]
GUIDES: list[dict] = [g for g in CONTENT["guides"] if g["publish"]]
GUIDES_INDEX: dict = CONTENT["guides_index"]
HINDI: dict[str, dict] = CONTENT["hindi"] if HINDI_REVIEWED else {}
HINDI_INDEX: dict = CONTENT["hindi_index"]


def content_date(item: dict) -> str:
    """When an item's main text last really changed: its own "content_updated" (set it when you rewrite the
    text), otherwise the day the pack went in. Never a build or deploy date."""
    return item.get("content_updated") or CONTENT_UPDATED
