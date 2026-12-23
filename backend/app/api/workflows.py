"""Workflows: run a chain of tools on uploaded files, and save chains to reuse (paid plans by default).

API keys may run workflows (ad hoc or saved) and list saved ones; creating, changing and deleting
saved workflows is for the website."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.jobs import accept_upload
from app.db import get_db
from app.deps import Identity, get_identity, require_verified
from app.models import Workflow
from app.services import plans
from app.services import workflows as wf
from app.services.ratelimit import rate_limit

router = APIRouter(prefix="/api/v1", tags=["workflows"])


def _limits(db: Session, ident: Identity) -> tuple[dict, dict]:
    ent = plans.entitlements(db, ident.user)
    lim = wf.limits(db, ent)
    if not lim["enabled"]:
        raise HTTPException(404, "Workflows are turned off at the moment.")
    return ent, lim


RUN_LIMITS = [Depends(rate_limit("jobs", 20, 3600, api=(60, 60)))]


def member(ident: Identity = Depends(get_identity)) -> Identity:
    """Workflows are for signed-in accounts with a verified email (free or paid); single tools stay open to everyone."""
    if not ident.user:
        raise HTTPException(401, "Workflows need a free account. Sign up or log in first.")
    return require_verified(ident)


async def _start(db: Session, ident: Identity, response: Response, raw, name: str, files: list[UploadFile],
                 saved: Workflow | None = None) -> dict:
    ent, lim = _limits(db, ident)
    try:
        chain = wf.validate_steps(db, raw, lim["max_steps"])
        wf.check_files(chain, len(files), lim)
    except wf.WorkflowError as e:
        raise HTTPException(400, str(e)) from None
    run_steps = []
    for t, opts in chain:
        if t.processor == "pdf_ocr":
            opts = {**opts, "_ocr_max_pages": ent["ocr_max_pages"]}
        run_steps.append({"tool": t.slug, "options": opts})
    accepts, extensions = chain[0][0].workflow_takes()
    result = await accept_upload(
        db, ident, response, ent, slug=wf.SLUG, extensions=extensions, accepts=accepts,
        options={"name": wf.clean_name(name), "steps": run_steps}, files=files,
        units=wf.units_for(chain, len(files)), long=True)
    if saved:
        saved.last_run_at = datetime.now(timezone.utc)
        db.commit()
    return result


@router.post("/workflows/run", status_code=201, dependencies=RUN_LIMITS)
async def run_workflow(
    response: Response,
    steps: str = Form(...),
    name: str = Form(""),
    workflow_id: str = Form(""),
    files: list[UploadFile] = File(...),
    ident: Identity = Depends(member),
    db: Session = Depends(get_db),
):
    """Run steps given in the request (the website builder, or an API client)."""
    try:
        raw = json.loads(steps)
    except json.JSONDecodeError:
        raise HTTPException(400, "Invalid steps.") from None
    saved = _own(db, ident, workflow_id, missing_ok=True) if workflow_id else None
    return await _start(db, ident, response, raw, name, files, saved)


@router.post("/workflows/{wid}/run", status_code=201, dependencies=RUN_LIMITS)
async def run_saved(
    wid: str,
    response: Response,
    passwords: str = Form("{}"),
    files: list[UploadFile] = File(...),
    ident: Identity = Depends(require_verified),
    db: Session = Depends(get_db),
):
    """Run one of your saved workflows. Password steps (e.g. Protect PDF) take their password from
    `passwords`: a JSON object from step number (1 = first step) to the password; never stored."""
    w = _own(db, ident, wid)
    try:
        pw = json.loads(passwords or "{}")
        if not isinstance(pw, dict) or not all(isinstance(v, str) for v in pw.values()):
            raise ValueError
    except ValueError:
        raise HTTPException(400, 'passwords must be a JSON object like {"3": "secret"}.') from None
    from app.tools.registry import TOOLS_BY_SLUG

    raw = []
    for i, st in enumerate(w.steps, 1):
        opts = dict(st.get("options") or {})
        t = TOOLS_BY_SLUG.get(st.get("tool"))
        for o in (t.options if t else ()):
            if o.type == "password" and str(i) in pw:
                opts[o.name] = pw[str(i)]
        raw.append({"tool": st.get("tool"), "options": opts})
    return await _start(db, ident, response, raw, w.name, files, w)


# ---------------------------------------------------------------- saved workflows
class WorkflowIn(BaseModel):
    name: str = Field(min_length=1, max_length=wf.NAME_MAX)
    steps: list = Field(min_length=1, max_length=20)


def _view(w: Workflow) -> dict:
    return {"id": str(w.id), "name": w.name, "steps": w.steps, "created_at": w.created_at.isoformat(),
            "updated_at": w.updated_at.isoformat(), "last_run_at": w.last_run_at.isoformat() if w.last_run_at else None}


def _own(db: Session, ident: Identity, wid: str, missing_ok: bool = False) -> Workflow | None:
    try:
        w = db.get(Workflow, uuid.UUID(wid))
    except ValueError:
        w = None
    if not w or w.user_id != ident.user.id:
        if missing_ok:
            return None
        raise HTTPException(404, "Workflow not found.")
    return w


def _checked(db: Session, body: WorkflowIn, lim: dict) -> list[dict]:
    try:
        return wf.stored_steps(wf.validate_steps(db, body.steps, lim["max_steps"], for_saving=True))
    except wf.WorkflowError as e:
        raise HTTPException(400, str(e)) from None


@router.get("/me/workflows")
def list_workflows(ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    _, lim = _limits(db, ident)
    rows = db.execute(select(Workflow).where(Workflow.user_id == ident.user.id)
                      .order_by(Workflow.updated_at.desc())).scalars()
    return {"workflows": [_view(w) for w in rows], "limits": lim}


def _no_key(ident: Identity) -> None:
    if ident.api_key:  # keys run and list workflows; changing them is for the website
        raise HTTPException(403, "Create and change workflows on the website; API keys can list and run them.")


@router.post("/me/workflows", status_code=201, dependencies=[Depends(rate_limit("workflow-save", 60, 3600))])
def save_workflow(body: WorkflowIn, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    _no_key(ident)
    _, lim = _limits(db, ident)
    count = db.scalar(select(func.count()).select_from(Workflow).where(Workflow.user_id == ident.user.id))
    if count >= lim["saved"]:
        raise HTTPException(403, "Saving workflows is part of paid plans." if lim["saved"] == 0
                            else f"You can keep up to {lim['saved']} workflows. Delete one to save another.")
    w = Workflow(user_id=ident.user.id, name=wf.clean_name(body.name), steps=_checked(db, body, lim))
    db.add(w)
    db.commit()
    return _view(w)


@router.put("/me/workflows/{wid}")
def update_workflow(wid: str, body: WorkflowIn, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    _no_key(ident)
    _, lim = _limits(db, ident)
    w = _own(db, ident, wid)
    w.name, w.steps = wf.clean_name(body.name), _checked(db, body, lim)
    db.commit()
    return _view(w)


@router.delete("/me/workflows/{wid}", status_code=204)
def delete_workflow(wid: str, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    _no_key(ident)
    w = _own(db, ident, wid)
    db.delete(w)
    db.commit()
    return Response(status_code=204)
