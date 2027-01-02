"""More questions for tool pages: problems people run into and the tool's real limits.

Each answer was checked against the processor in worker/processors.py (2027-01-02). If a tool's
behaviour changes, change its answer here too. Added after the content pack's and the registry's own
questions, before the general privacy answer.
"""

_PDF_LOCKED = ("It says the PDF is password-protected. What now?",
               "A locked file can't be changed. Open it with Unlock PDF using its password, then use this tool on the "
               "unlocked copy.")

_PAGE_ORDER = ("Can I change the order of the pages?",
               "Yes. Each picture becomes one page, in the order of your file list. Drag a file, or use its arrows, to "
               "move it before you start.")

_ONE_FRAME = "An animated GIF keeps only its first frame."

TOOL_FAQS: dict[str, tuple[tuple[str, str], ...]] = {
    "delete-pages": (
        ("Are the bookmarks kept?",
         "No. The new file has the remaining pages exactly as they looked, but not the bookmarks list or the "
         "document title."),
        _PDF_LOCKED,
    ),
    "rearrange-pages": (
        ("How do I move one page to the end?",
         "Type the other pages first and that page last. For a 10-page file, 2-10,1 moves the first page to the end."),
        ("Are the bookmarks kept?",
         "No. The new file has the pages in their new order, but not the bookmarks list or the document title."),
    ),
    "insert-pages": (
        ("What if I type a number bigger than the page count?",
         "You get a message with the real number of pages in the main PDF. Type that number to add the new pages "
         "at the end."),
        ("Are the bookmarks kept?",
         "No. The pages of both files are kept as they looked, but bookmarks and document titles are left out."),
        _PDF_LOCKED,
    ),
    "rotate-pdf": (
        ("A page was already sideways. Why is it still wrong?",
         "The turn you choose is added to the way the page already faces. For a page that is upside down, choose "
         "180°. Look at the previews before you start."),
        ("Are bookmarks and links kept?",
         "Yes. Only the direction of the pages changes. Bookmarks, links and the document title stay as they were."),
    ),
    "png-to-pdf": (
        _PAGE_ORDER,
        ("Will screenshots stay sharp?",
         "Each picture is stored in the PDF as a high-quality JPG, which keeps the file small. Very small text in a "
         "screenshot can look slightly soft if you zoom in a long way."),
    ),
    "image-to-pdf": (
        _PAGE_ORDER,
        ("My phone photo looks sideways. Will the page be sideways too?",
         "No. Phones save a note saying which way is up, and the picture is turned to match before it goes on the "
         "page."),
        ("What happens to wide pictures on A4?",
         "They get a landscape page, so they aren't shrunk to fit a tall one. With \"Fit image\" every page is the "
         "shape of its picture."),
    ),
    "rotate-image": (
        ("Which format do I get back?",
         "JPG, PNG and WebP come back in the same format. HEIC, GIF, BMP, TIFF and other formats come back as PNG. "
         + _ONE_FRAME),
        ("Is the location data removed?",
         "Yes. The rotated copy doesn't include the hidden photo details (EXIF), such as GPS location and camera "
         "model."),
    ),
    "webp-converter": (
        ("Can I convert an animated GIF?",
         "Only as a still picture. " + _ONE_FRAME),
        ("Can I convert several images at once?",
         "Yes, up to 20. With more than one image you download them together as a ZIP."),
    ),
    "ico-generator": (
        ("My picture isn't square. What happens?",
         "By default the whole picture is fitted inside the square and the empty sides stay transparent. Choose "
         "\"Crop to a centred square\" to fill the square instead; the edges that don't fit are cut off."),
        ("Which sizes are inside the file?",
         "16, 24, 32, 48, 64, 128 and 256 pixels. You can also choose only 16, 32 and 48, or only 256."),
    ),
    "text-to-pdf": (
        ("Does it work with Hindi, Arabic or other scripts?",
         "Yes. Save the text file as UTF-8, which most editors do by default. Right-to-left lines, such as Arabic "
         "or Urdu, start from the right."),
        ("Why are some long lines split?",
         "A line that is wider than the page continues on the next line, sometimes in the middle of a word. English "
         "letters are all the same width, so columns lined up with spaces stay lined up."),
        ("Is there a length limit?",
         "Up to 50,000 lines."),
    ),
    "create-zip": (
        ("Which files can I add?",
         "PDFs, images, Word (including RTF), Excel and PowerPoint files and their OpenDocument versions, plain "
         "text, CSV, JSON and XML. Up to 20 files at a time."),
        ("Two of my files have the same name. What happens?",
         "Both are kept. The second one gets -1 added to its name, for example report-1.pdf."),
        ("Can I put a password on the ZIP?",
         "No. The ZIP isn't encrypted. To lock a PDF, use Protect PDF before you add it."),
    ),
    "extract-zip": (
        ("Can I open a password-protected ZIP?",
         "No. Encrypted archives are refused. Extract it on your own computer with the password instead."),
        ("What happens to the folders inside?",
         "Each file gets its own download link. A file from a folder keeps the folder in its name: photos/trip.jpg "
         "becomes photos_trip.jpg."),
    ),
}
