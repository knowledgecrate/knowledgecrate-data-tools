"""Runs a workflow job: each step's results are the next step's inputs. Intermediate files stay in the
job's work folder and are deleted with it; only the final results are kept.

"each" steps run once per file, "all" steps once with every file (registry.WORKFLOW_IO). A step that
packs several results into a ZIP (split, PDF to images) is unpacked for the next step. Files that come
out of the user's archive are checked like uploads; those the next step can't take are skipped with a note.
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


def run(steps: list[dict], inputs: list[In], work: Path, progress: Callable[[str], None]) -> list[Out]:
    files = list(inputs)
    notes: list[str] = []
    n = len(steps)
    for i, step in enumerate(steps, 1):
        tool = TOOLS_BY_SLUG.get(step["tool"])
        if not tool or tool.processor not in WORKFLOW_IO:
            raise RuntimeError("workflow step without a processor")
        progress(_label(i, n, tool.name))
        fn, (shape, _) = PROCESSORS[tool.processor], WORKFLOW_IO[tool.processor]
        opts = step["options"]
        takes = tool.workflow_takes()[0]
        skipped = [f for f in files if f.mime not in takes]
        from_archive = i > 1 and TOOLS_BY_SLUG[steps[i - 2]["tool"]].processor in WORKFLOW_UNPACKS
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

        last = i == n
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

    note = " ".join(dict.fromkeys(notes))[:500] or None
    if len(files) == 1:
        f = files[0]
        return Result([Out(f.path, f.name, f.mime)], note)
    bundle = _zip([(f.path, f.name) for f in files], work / "results.zip")
    return Result([Out(bundle, "workflow-results.zip", ZIP_MIME)],
                  " ".join(filter(None, [f"{len(files)} files, packed into one ZIP.", note]))[:500])
