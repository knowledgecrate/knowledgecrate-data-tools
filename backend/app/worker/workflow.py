"""Runs a workflow job: each step's results are the next step's inputs. Intermediate files stay in the
job's work folder and are deleted with it; only the final results are kept.

"each" steps run once per file, "all" steps once with every file (registry.WORKFLOW_IO). A step that
packs several results into a ZIP (split, PDF to images) is unpacked for the next step. Files that come
out of the user's archive are checked like uploads; those the next step can't take are skipped with a note.

A workflow may end in a check (services/workflows.py): each file goes to the "yes" or "no" branch, which
runs its own steps; a branch can leave its files out of the results and ask for an email, which the
API sends (Result.notice). If no file is left, the result is a short report of where each file went.
"""
from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Callable

from app.services.validation import ValidationFailed, validate_file
from app.tools.registry import TOOLS_BY_SLUG, WORKFLOW_EXPAND, WORKFLOW_IO, WORKFLOW_UNPACKS
from app.worker.processors import PROCESSORS, ZIP_MIME, In, Out, Result, _zip, _PREVIEW_MIME
from app.worker.sandbox import ToolError

MAX_FILES = 200  # files between two steps (e.g. a long PDF split into pages)


def _unzip_own(out: Out, dest: Path) -> list[In]:
    """A ZIP this server just made (split parts, page images): safe to unpack by its own names."""
    dest.mkdir(parents=True, exist_ok=True)
    files: list[In] = []
    with zipfile.ZipFile(out.path) as z:
        for k, info in enumerate(i for i in z.infolist() if not i.is_dir()):
            p = dest / f"p{k}"
            with z.open(info) as src, p.open("wb") as f:
                while chunk := src.read(1 << 20):
                    f.write(chunk)
            name = Path(info.filename).name
            files.append(In(p, name, _PREVIEW_MIME.get(Path(name).suffix.lower(), "application/octet-stream")))
    return files


def _label(i: int, n: int, name: str) -> str:
    return f"Step {i} of {n}: {name}"[:120]


def run(steps: list[dict], inputs: list[In], work: Path, progress: Callable[[str], None], branch: dict | None = None) -> list[Out]:
    notes: list[str] = []
    if not branch:
        return _finish(_chain(steps, list(inputs), work, progress, notes, 1, len(steps)), work, notes)
    yes_steps, no_steps = branch["yes"]["steps"], branch["no"]["steps"]
    total = len(steps) + len(yes_steps) + len(no_steps)
    files = _chain(steps, list(inputs), work, progress, notes, 1, total, final=False) if steps else list(inputs)
    progress(f"Checking {len(files)} file{'s' if len(files) != 1 else ''}")
    check = branch["check"]
    went = {"yes": [], "no": []}
    for f in files:
        went["yes" if matches(check, f) else "no"].append(f)
    from app.services.workflows import describe_check

    what = describe_check(check)
    notes.insert(0, f"Check ({what}): {len(went['yes'])} of {len(files)} file{'s' if len(files) != 1 else ''} matched.")
    kept: list[In] = []
    first = {"yes": len(steps) + 1, "no": len(steps) + len(yes_steps) + 1}
    for key, label in (("yes", "if yes"), ("no", "if no")):
        arm, these = branch[key], went[key]
        if these and arm["steps"]:
            these = _chain(arm["steps"], these, work / key, progress, notes, first[key], total,
                           after_unpack=bool(steps) and TOOLS_BY_SLUG[steps[-1]["tool"]].processor in WORKFLOW_UNPACKS)
        if arm["keep"]:
            kept += these
    emails = [k for k in ("yes", "no") if branch[k]["email"] and went[k]]
    if not kept:
        report = work / "check-report.txt"
        lines = [f"Check: {what}", ""] + [f"{'yes' if f in went['yes'] else 'no '}  {f.name}" for f in files]
        report.write_text("\n".join(lines) + "\n\nThe workflow leaves these files out of the results.\n", encoding="utf-8")
        kept = [In(report, "check-report.txt", "text/plain")]
    r = _finish(kept, work, notes)
    r.notice = {"check": what, "total": len(files), "yes": len(went["yes"]), "no": len(went["no"]), "branches": emails} if emails else None
    return r


def matches(check: dict, f: In) -> bool:
    """Does this file pass the check? Text is compared ignoring case and spacing."""
    kind = check["type"]
    if kind == "size":
        return f.path.stat().st_size > check["mb"] * 1024 * 1024
    if kind == "pages":
        return f.mime == "application/pdf" and _pdf(f).page_count > check["pages"]
    if f.mime not in ("application/pdf", "text/plain"):
        return False  # e.g. an image from an archive: it has no text to look in
    from app.services.workflows import check_words

    words = [" ".join(w.casefold().split()) for w in check_words(check["words"])]
    found: set[str] = set()
    for text in _texts(f):
        t = " ".join(text.casefold().split())
        found |= {w for w in words if w in t}
        if (check["match"] == "any" and found) or len(found) == len(words):
            break
    return bool(found) if check["match"] == "any" else len(found) == len(words)


TEXT_LIMIT = 20 * 1024 * 1024  # characters of text a check reads from one file
PAGE_LIMIT = 2000


def _pdf(f: In):
    import fitz

    if f.mime != "application/pdf":
        raise ToolError(f"The check needs a PDF; it received {f.mime}.")
    try:
        doc = fitz.open(f.path)
    except Exception:  # noqa: BLE001
        raise ToolError("The check couldn't open a PDF: it may be damaged.") from None
    if doc.needs_pass:
        raise ToolError("The check can't read a password-protected PDF. Add Unlock PDF before the check.")
    return doc


def _texts(f: In):
    """The file's text in pieces (a PDF page at a time), up to TEXT_LIMIT characters in all."""
    read = 0
    if f.mime == "application/pdf":
        doc = _pdf(f)
        for k, page in enumerate(doc):
            if k >= PAGE_LIMIT or read >= TEXT_LIMIT:
                break
            t = page.get_text()
            read += len(t)
            yield t
        return
    if f.mime != "text/plain":
        raise ToolError(f"The check looks for words in PDFs and text files; it received {f.mime}.")
    with f.path.open(encoding="utf-8", errors="replace") as fh:
        overlap = ""
        while read < TEXT_LIMIT and (chunk := fh.read(1 << 20)):
            read += len(chunk)
            yield overlap + chunk
            overlap = chunk[-200:]  # a phrase split across two pieces is still found


def _chain(steps: list[dict], files: list[In], work: Path, progress: Callable[[str], None], notes: list[str],
           first_no: int, total: int, final: bool = True, after_unpack: bool = False) -> list[In]:
    """Run tool steps one after another; step numbers start at `first_no` out of `total`. With `final`
    false (steps before a check) the last step's ZIPs are unpacked like between two steps."""
    n = len(steps)
    for j, step in enumerate(steps, 1):
        i = first_no + j - 1
        tool = TOOLS_BY_SLUG.get(step["tool"])
        if not tool or tool.processor not in WORKFLOW_IO:
            raise RuntimeError("workflow step without a processor")
        progress(_label(i, total, tool.name))
        fn, (shape, _) = PROCESSORS[tool.processor], WORKFLOW_IO[tool.processor]
        opts = step["options"]
        takes = tool.workflow_takes()[0]
        skipped = [f for f in files if f.mime not in takes]
        from_archive = (j > 1 and TOOLS_BY_SLUG[steps[j - 2]["tool"]].processor in WORKFLOW_UNPACKS) or (j == 1 and after_unpack)
        if skipped and from_archive:
            files = [f for f in files if f.mime in takes]
            notes.append(f"{len(skipped)} file{'s' if len(skipped) != 1 else ''} from the archive {'were' if len(skipped) != 1 else 'was'} "
                         f"skipped: {tool.name} can't use {'them' if len(skipped) != 1 else 'it'}.")
        elif skipped:
            raise ToolError(f"Step {i} ({tool.name}) can't use the {skipped[0].mime} file from the step before.")
        if not files:
            raise ToolError(f"Step {i} ({tool.name}): no files left to process.")

        step_dir = work / f"s{i}"
        outs: list[Out] = []
        try:
            if shape == "all":
                if not tool.min_files <= len(files) <= tool.max_files:
                    raise ToolError(f"needs between {tool.min_files} and {tool.max_files} files; it received {len(files)}.")
                step_dir.mkdir(parents=True)
                r = fn(files, opts, step_dir)
                outs, note = list(r), getattr(r, "note", None)
                if note:
                    notes.append(f"{tool.name}: {note}")
            else:
                for k, f in enumerate(files):
                    d = step_dir / str(k)
                    d.mkdir(parents=True)
                    r = fn([f], opts, d)
                    outs.extend(r)
                    note = getattr(r, "note", None)
                    if note and len(files) == 1:
                        notes.append(f"{tool.name}: {note}")
        except (ToolError, ValidationFailed) as e:
            raise ToolError(f"Step {i} ({tool.name}): {e}") from None

        last = j == n and final
        nxt: list[In] = []
        for k, o in enumerate(outs):
            if not last and tool.processor in WORKFLOW_EXPAND and o.mime == ZIP_MIME:
                nxt.extend(_unzip_own(o, step_dir / f"unz{k}"))
            elif not last and tool.processor in WORKFLOW_UNPACKS:
                try:  # the user's own files: check their real type like an upload
                    mime = validate_file(o.path, Path(o.name).suffix.lower(), ())
                except ValidationFailed:
                    mime = "application/octet-stream"
                nxt.append(In(o.path, o.name, mime))
            else:
                nxt.append(In(o.path, o.name, o.mime))
        if len(nxt) > MAX_FILES:
            raise ToolError(f"Step {i} ({tool.name}) produced more than {MAX_FILES} files, which is more than a workflow can pass on.")
        files = nxt
    return files


def _finish(files: list[In], work: Path, notes: list[str]) -> Result:
    note = " ".join(dict.fromkeys(notes))[:500] or None
    if len(files) == 1:
        f = files[0]
        return Result([Out(f.path, f.name, f.mime)], note)
    bundle = _zip([(f.path, f.name) for f in files], work / "results.zip")
    return Result([Out(bundle, "workflow-results.zip", ZIP_MIME)],
                  " ".join(filter(None, [f"{len(files)} files, packed into one ZIP.", note]))[:500])
