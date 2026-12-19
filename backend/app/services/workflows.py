"""Workflows: chains of job tools run as one job (the worker side is worker/workflow.py).

A step is {"tool": slug, "options": {...}}. Steps are checked here against the registry like a single
tool's options, plus: the tool must be allowed in workflows (registry.WORKFLOW_IO), each step must be
able to take what the step before it produces, and the number of steps and files follows the plan.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.services import settings_store
from app.services.catalogue import visible_tool
from app.services.options import OptionError, validate_options
from app.tools.registry import WORKFLOW_IO, ToolDef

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
    out: list[tuple[ToolDef, dict]] = []
    for i, step in enumerate(raw, 1):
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
            raise WorkflowError(f"Step {i + 1} ({cur.name}) can't use what step {i} ({prev.name}) produces.")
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
