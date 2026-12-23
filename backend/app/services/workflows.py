"""Workflows: chains of job tools run as one job (the worker side is worker/workflow.py).

A step is {"tool": slug, "options": {...}}. Steps are checked here against the registry like a single
tool's options, plus: the tool must be allowed in workflows (registry.WORKFLOW_IO), each step must be
able to take what the step before it produces, and the number of steps and files follows the plan.

A workflow may end in one check (paid plans by default) that sends each file one of two ways:
{"check": {...}, "yes": arm, "no": arm}, an arm being {"steps": [...], "email": bool, "keep": bool}.
Checks: "words" (PDF or text contains any/all of the words), "size" (larger than so many MB),
"pages" (PDF has more than so many pages). "email" queues a note to the account's own address when
at least one file went that way; "keep": false leaves those files out of the results.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.services import settings_store
from app.services.catalogue import visible_tool
from app.services.options import OptionError, validate_options
from app.tools.registry import ANY_IMAGE_EXT, ANY_UPLOAD, PDF, TEXT, WORKFLOW_IO, ToolDef

SLUG = "workflow"  # Job.tool_slug of a workflow run
NAME_MAX = 80


class WorkflowError(ValueError):
    pass


def limits(db: Session, ent: dict) -> dict:
    """Steps, files per run and saved workflows for this person (Admin → Settings → workflows)."""
    cfg = settings_store.get(db, "workflows")
    tier = "free" if ent.get("plan", "free") == "free" else "paid"
    return {
        "enabled": bool(cfg.get("enabled", True)),
        "max_steps": max(1, min(int(cfg.get(f"{tier}_max_steps", 3)), 20)),
        "batch_files": max(1, min(int(cfg.get(f"{tier}_batch_files", 1)), int(ent["max_files_per_job"]))),
        "saved": max(0, min(int(cfg.get(f"{tier}_saved", 0)), 500)),
        "conditions": bool(cfg.get(f"{tier}_conditions", tier == "paid")),
    }


def _secret_names(t: ToolDef) -> set[str]:
    return {o.name for o in t.options if o.type == "password"}


def validate_steps(db: Session, raw: Any, max_steps: int, *, for_saving: bool = False) -> list[tuple[ToolDef, dict]]:
    """Check a list of steps; returns (tool, clean options) pairs. When saving, password options may be
    empty (they are asked for at each run and never stored)."""
    if not isinstance(raw, list) or not raw:
        raise WorkflowError("Add at least one step.")
    if len(raw) > max_steps:
        raise WorkflowError(f"Your plan allows up to {max_steps} steps in a workflow.")
    return _chain(db, raw, 1, for_saving)


def _chain(db: Session, raw: list, first_no: int, for_saving: bool) -> list[tuple[ToolDef, dict]]:
    """Tool steps numbered from `first_no` (step numbers run on through both branches)."""
    out: list[tuple[ToolDef, dict]] = []
    for i, step in enumerate(raw, first_no):
        if not isinstance(step, dict) or not isinstance(step.get("tool"), str) or not isinstance(step.get("options", {}), dict):
            raise WorkflowError(f"Step {i} is not valid.")
        t = visible_tool(db, step["tool"])
        if not t or t.mode != "job" or t.input != "files" or t.processor not in WORKFLOW_IO:
            raise WorkflowError(f"Step {i}: this tool can't be used in a workflow.")
        opts = dict(step.get("options") or {})
        if for_saving:
            for name in _secret_names(t):
                opts[name] = "x" * 64  # placeholder so required/length checks pass; removed below
        try:
            clean = validate_options(t, opts)
        except OptionError as e:
            raise WorkflowError(f"Step {i} ({t.name}): {e}") from None
        if t.processor == "pdf_watermark" and clean.get("kind") != "text":
            raise WorkflowError(f"Step {i} ({t.name}): in a workflow the watermark must be text.")
        if for_saving:
            for name in _secret_names(t):
                clean.pop(name, None)
        out.append((t, clean))
    for i in range(1, len(out)):
        prev, cur = out[i - 1][0], out[i][0]
        if not set(WORKFLOW_IO[prev.processor][1]) & set(cur.workflow_takes()[0]):
            raise WorkflowError(f"Step {first_no + i} ({cur.name}) can't use what step {first_no + i - 1} ({prev.name}) produces.")
    return out


# ---------------------------------------------------------------- the check and its two branches
CHECK_TAKES = {"words": PDF + TEXT, "size": ANY_UPLOAD, "pages": PDF}
CHECK_EXTS = {"words": (".pdf", ".txt"), "pages": (".pdf",),
              "size": (".pdf", ".txt", ".docx", ".xlsx", ".pptx", ".csv", ".json", ".xml") + ANY_IMAGE_EXT}
WORDS_MAX, WORD_LEN = 20, 60


def check_words(text: str) -> list[str]:
    """The words of a "contains" check: separated by commas or new lines."""
    return [w for w in (" ".join(x.split()) for x in str(text).replace("\n", ",").split(",")) if w]


def describe_check(c: dict) -> str:
    """Short description for notes and emails: never the words themselves (they may be private)."""
    if c["type"] == "words":
        return "contains all of your words" if c["match"] == "all" else "contains one of your words"
    if c["type"] == "size":
        return f"larger than {c['mb']:g} MB"
    return f"more than {c['pages']} pages"


def _clean_check(raw: Any) -> dict:
    if not isinstance(raw, dict) or raw.get("type") not in CHECK_TAKES:
        raise WorkflowError("Choose what the check looks at.")
    kind = raw["type"]
    try:
        if kind == "words":
            words = check_words(raw.get("words", ""))
            if not words:
                raise WorkflowError("Check: enter at least one word or phrase to look for.")
            if len(words) > WORDS_MAX or any(len(w) > WORD_LEN for w in words):
                raise WorkflowError(f"Check: up to {WORDS_MAX} words or phrases, each up to {WORD_LEN} characters.")
            match = raw.get("match", "any")
            if match not in ("any", "all"):
                raise WorkflowError("Check: choose whether any or all of the words must appear.")
            return {"type": kind, "words": ", ".join(words), "match": match}
        if kind == "size":
            mb = float(raw.get("mb"))
            if not 0.01 <= mb <= 1000:
                raise WorkflowError("Check: the size must be between 0.01 and 1000 MB.")
            return {"type": kind, "mb": round(mb, 2)}
        pages = int(raw.get("pages"))
        if not 1 <= pages <= 10000:
            raise WorkflowError("Check: the number of pages must be between 1 and 10000.")
        return {"type": kind, "pages": pages}
    except WorkflowError:
        raise
    except (TypeError, ValueError):
        raise WorkflowError("Check: enter a number.") from None


def validate_workflow(db: Session, steps_raw: Any, branch_raw: Any, lim: dict, *, for_saving: bool = False) -> dict:
    """Check steps and, if given, the check with its branches. Returns {"steps", "branch", "yes", "no"}:
    clean (tool, options) chains for the steps and each branch, and the clean branch description."""
    if branch_raw in (None, "", {}):
        return {"steps": validate_steps(db, steps_raw, lim["max_steps"], for_saving=for_saving), "branch": None, "yes": [], "no": []}
    if not lim.get("conditions"):
        raise WorkflowError("Checks with two branches are part of paid plans.")
    if not isinstance(branch_raw, dict):
        raise WorkflowError("The check is not valid.")
    if steps_raw in (None, ""):
        steps_raw = []
    if not isinstance(steps_raw, list):
        raise WorkflowError("Steps are not valid.")
    check = _clean_check(branch_raw.get("check"))
    arms_raw = {k: branch_raw.get(k) or {} for k in ("yes", "no")}
    if not all(isinstance(a, dict) and isinstance(a.get("steps", []), list) for a in arms_raw.values()):
        raise WorkflowError("A branch is not valid.")
    total = len(steps_raw) + sum(len(a.get("steps", [])) for a in arms_raw.values())
    if total > lim["max_steps"]:
        raise WorkflowError(f"Your plan allows up to {lim['max_steps']} steps in a workflow, counting both branches.")
    main = _chain(db, steps_raw, 1, for_saving)
    yes = _chain(db, arms_raw["yes"].get("steps", []), len(main) + 1, for_saving)
    no = _chain(db, arms_raw["no"].get("steps", []), len(main) + len(yes) + 1, for_saving)
    a_yes, a_no = arms_raw["yes"], arms_raw["no"]
    if not main and not yes and not no and not any(a.get("email") is True or a.get("keep") is False for a in (a_yes, a_no)):
        raise WorkflowError("Add a step before the check or in one of its branches.")
    arriving = set(WORKFLOW_IO[main[-1][0].processor][1]) if main else None
    takes = set(CHECK_TAKES[check["type"]])
    if arriving is not None and not arriving & takes:
        raise WorkflowError(f"The check can't look at what step {len(main)} ({main[-1][0].name}) produces.")
    for label, arm, first_no in (("If yes", yes, len(main) + 1), ("If no", no, len(main) + len(yes) + 1)):
        if arm and arriving is not None and not arriving & set(arm[0][0].workflow_takes()[0]):
            raise WorkflowError(f"Step {first_no} ({arm[0][0].name}, {label}) can't use what reaches the check.")
    arms = {}
    for key, chain in (("yes", yes), ("no", no)):
        a = arms_raw[key]
        keep = a.get("keep", True) is not False
        if chain and not keep:
            raise WorkflowError("A branch with steps keeps its results: remove the steps or keep the files.")
        arms[key] = {"steps": chain, "email": a.get("email") is True, "keep": keep}
    return {"steps": main, "branch": {"check": check, **arms}, "yes": yes, "no": no}


def first_takes(plan: dict) -> tuple[list[str], tuple[str, ...]]:
    """File types and extensions a run accepts: those of the first step, or with no step before the
    check, those every first branch step and the check can all use."""
    if plan["steps"]:
        return plan["steps"][0][0].workflow_takes()
    kind = plan["branch"]["check"]["type"]
    takes = set(CHECK_TAKES[kind])
    exts: set[str] | None = None
    for arm in (plan["yes"], plan["no"]):
        if arm:
            a, e = arm[0][0].workflow_takes()
            takes &= set(a)
            exts = set(e) if exts is None else exts & set(e)
    if not takes:
        raise WorkflowError("No file type works with the check and the first step of each branch.")
    return sorted(takes), tuple(sorted(exts if exts is not None else CHECK_EXTS[kind]))


def plan_units(plan: dict, n_files: int) -> int:
    return units_for(plan["steps"], n_files) if plan["steps"] else n_files


def plan_check_files(plan: dict, n_files: int, lim: dict) -> None:
    if plan["steps"]:
        return check_files(plan["steps"], n_files, lim)
    if n_files > lim["batch_files"]:
        raise WorkflowError("Your plan runs a workflow on one file at a time." if lim["batch_files"] == 1
                            else f"Your plan allows up to {lim['batch_files']} files per run.")


def run_branch(plan: dict) -> dict | None:
    """The branch as the worker gets it: steps with their options (passwords included for this run)."""
    b = plan["branch"]
    if not b:
        return None
    return {"check": b["check"], **{k: {"steps": [{"tool": t.slug, "options": o} for t, o in b[k]["steps"]],
                                         "email": b[k]["email"], "keep": b[k]["keep"]} for k in ("yes", "no")}}


def stored_branch(plan: dict) -> dict | None:
    """The branch as saved or kept with a finished job: no password values."""
    b = plan["branch"]
    if not b:
        return None
    return {"check": b["check"], **{k: {"steps": stored_steps(b[k]["steps"]), "email": b[k]["email"], "keep": b[k]["keep"]}
                                    for k in ("yes", "no")}}


def numbered_steps(steps: list, branch: dict | None) -> list[dict]:
    """Every tool step in run order (main, then "If yes", then "If no"): step numbers for passwords."""
    out = [s for s in steps if isinstance(s, dict)]
    for k in ("yes", "no"):
        out += [s for s in ((branch or {}).get(k) or {}).get("steps", []) if isinstance(s, dict)]
    return out


def units_for(steps: list[tuple[ToolDef, dict]], n_files: int) -> int:
    """Jobs counted for a run: one per file when the first step handles files one at a time,
    one when it combines them (as merge, images to PDF and ZIP count on their own)."""
    return n_files if WORKFLOW_IO[steps[0][0].processor][0] == "each" else 1


def check_files(steps: list[tuple[ToolDef, dict]], n_files: int, lim: dict) -> None:
    first = steps[0][0]
    if WORKFLOW_IO[first.processor][0] == "all":
        if not first.min_files <= n_files <= first.max_files:
            raise WorkflowError(f"The first step ({first.name}) needs between {first.min_files} and {first.max_files} files.")
    elif n_files > lim["batch_files"]:
        raise WorkflowError("Your plan runs a workflow on one file at a time." if lim["batch_files"] == 1
                            else f"Your plan allows up to {lim['batch_files']} files per run.")


def stored_steps(steps: list[tuple[ToolDef, dict]]) -> list[dict]:
    """Steps as saved or kept with a finished job: no password values."""
    return [{"tool": t.slug, "options": {k: v for k, v in o.items()
                                         if k not in _secret_names(t) and k not in t.preset and not k.startswith("_")}}
            for t, o in steps]


def clean_name(name: Any) -> str:
    n = " ".join(str(name or "").split())[:NAME_MAX]
    return n or "Workflow"
