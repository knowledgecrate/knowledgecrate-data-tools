"""Extra questions for tool pages: problems people run into and the limits that apply.

Each answer must describe what the processor really does (backend/app/worker/processors.py); no invented figures.
The "What happens to my files?" answer is added to every tool by registry._t.
"""
from __future__ import annotations

FAQS: dict[str, tuple[tuple[str, str], ...]] = {
    "merge-pdf": (
        ("Can I change the order of the files?",
         "Yes. Drag the files in the list before you press Merge PDF; the file at the top becomes the first pages. "
         "To move single pages around after merging, use Rearrange pages."),
        ("Why does it say a PDF is password-protected?",
         "A PDF that needs a password to open cannot be read, so it cannot be merged. Open it with Unlock PDF using its "
         "password, then merge the unlocked copy."),
        ("Will the quality drop?",
         "No. Pages are copied as they are: text stays sharp and pictures are not compressed again. Pages of different sizes "
         "keep their own size; use Resize PDF pages afterwards if they should all be A4."),
        ("Is anything left out of the merged file?",
         "The pages, with their text, pictures and links, are kept. The bookmark list (outline) of the original files is not, "
         "and fillable form fields may stop working, so fill in and save any forms before merging."),
        ("How many files can I merge?",
         "Between 2 and 20 PDFs at a time. Each file must fit within the upload size your plan allows, shown in the drop area. "
         "For more than 20, merge in batches and then merge the results."),
    ),
    "split-pdf": (
        ("How do I write the page ranges?",
         "Separate the PDFs you want with semicolons and the pages inside one PDF with commas: 1-3;4,6;7-10 gives three files. "
         "A range must go upwards (3-1 is refused) and a page can appear only once inside a part."),
        ("It says a page does not exist. Why?",
         "The range asks for a page number higher than the number of pages in the PDF. The message tells you how many pages "
         "the file has, so you can correct the range."),
        ("Do the parts lose quality?",
         "No. Pages are copied without being changed, so text and pictures look exactly as they did in the original."),
        ("I only need a few pages, not a ZIP. Is there a quicker way?",
         "Use Extract pages: it gives one PDF containing just the pages you list."),
    ),
    "compress-pdf": (
        ("Why did my PDF hardly get smaller?",
         "Compression shrinks the pictures inside a PDF. A file that is mostly text, fonts or drawings has little to remove; "
         "scanned documents and PDFs full of photos shrink the most."),
        ("Which strength should I choose?",
         "Recommended (150 dpi) reads well on screen and prints acceptably. Strong (72 dpi) is for screen-only reading and email; "
         "small print in scans can become hard to read. Light (300 dpi) keeps print quality and saves less."),
        ("Can I compress a password-protected PDF?",
         "Not directly. Remove the password with Unlock PDF first, compress, and protect it again with Protect PDF if you need to."),
    ),
    "compress-image": (
        ("Why did my PNG lose its transparent background?",
         "With Target file size and \"Save as JPG\" on, the picture is saved as JPG, which has no transparency, so transparent "
         "areas become white. Turn \"Save as JPG\" off to keep the PNG format, but expect a larger file."),
        ("Does compressing remove the photo's location and camera details?",
         "Yes. Camera details and GPS location stored in the photo are not copied to the compressed file. "
         "The picture is turned the right way up first, so it doesn't end up sideways."),
        ("What sizes can I aim for?",
         "Any target from 5 KB to 10 MB. Quality runs from 10 to 95; 75 is a good start for photos you will look at on a phone."),
    ),
    "resize-image": (
        ("Will making a small picture bigger make it sharper?",
         "No. Enlarging spreads the same detail over more pixels, so it looks softer. Start from the largest original you have. "
         "The limit is 10,000 pixels on a side or 400%."),
        ("Why are my width and height not exactly what I typed?",
         "With \"Keep aspect ratio\" on, the picture is fitted inside your width and height without stretching, so one side can come out "
         "smaller. Turn it off for exact numbers, or use Crop image to cut to the shape first."),
        ("Does resizing change the file format?",
         "No. A JPG stays a JPG and a PNG stays a PNG. Camera details and GPS location are not copied to the resized file."),
    ),
    "images-to-pdf": (
        ("Can I mix different picture formats?",
         "Yes. JPG, PNG, WebP, HEIC and the other listed formats can go into the same PDF, up to 20 pictures at a time."),
        ("Which page size should I pick?",
         "A4 suits documents that will be printed or uploaded to forms. \"Fit image\" makes every page the exact size of its picture, "
         "with no white border, which suits photos and slides."),
    ),
}
