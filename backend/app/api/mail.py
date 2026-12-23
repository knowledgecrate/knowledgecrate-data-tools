"""Account → Email automation: the mailbox we read and the rules that run a saved workflow on new emails.

Managed only from a signed-in browser session (outside deps.API_PATHS, like webhooks). The app
password is checked against the mail server before it is saved, stored encrypted and never returned.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import audit
from app.db import get_db
from app.deps import Identity, require_verified
from app.models import MailConnection, MailRule, MailRun, Workflow
from app.services import crypto
from app.services import mail_automation as ma
from app.services import workflows as wf
from app.services.ratelimit import rate_limit

router = APIRouter(prefix="/api/v1/account/mail", tags=["mail"])
ALLOW = None  # tests point this at a check that lets a local server through


def _require_allowed(db: Session, ident: Identity) -> None:
    if not ma.allowed(db, ident.user):
        raise HTTPException(403, "Email automation is part of paid plans.")


def _conn(db: Session, ident: Identity) -> MailConnection | None:
    return db.execute(select(MailConnection).where(MailConnection.user_id == ident.user.id)).scalar_one_or_none()


def _workflows(db: Session, ident: Identity) -> list[Workflow]:
    return db.execute(select(Workflow).where(Workflow.user_id == ident.user.id).order_by(Workflow.name)).scalars().all()


def _problem(db: Session, ident: Identity, w: Workflow | None, source: str) -> str | None:
    try:
        ma.plan_for(db, ident.user, w, source)
    except ma.MailError as e:
        return str(e)
    return None


@router.get("")
def overview(ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    cfg = ma.settings(db)
    c = _conn(db, ident)
    flows = _workflows(db, ident)
    by_id = {w.id: w for w in flows}
    rules = db.execute(select(MailRule).where(MailRule.user_id == ident.user.id).order_by(MailRule.created_at)).scalars().all()
    runs = db.execute(select(MailRun).where(MailRun.user_id == ident.user.id).order_by(MailRun.id.desc()).limit(30)).scalars().all()
    ok = ma.allowed(db, ident.user)
    return {
        "allowed": ok,
        "connection": ma.connection_view(c) if c else None,
        "rules": [ma.rule_view(r, by_id) | {"problem": _problem(db, ident, by_id.get(r.workflow_id), r.source) if ok else None}
                  for r in rules],
        "runs": [ma.run_view(r) for r in runs],
        "workflows": [{"id": str(w.id), "name": w.name,
                       "problems": {s: _problem(db, ident, w, s) for s in ma.SOURCES} if ok else {}} for w in flows],
        "limits": {k: cfg.get(k) for k in ("check_minutes", "max_rules", "max_message_mb", "attach_max_mb", "max_per_check")},
    }


class ConnectionIn(BaseModel):
    host: str = Field(min_length=4, max_length=253)
    username: str = Field(min_length=1, max_length=254)
    password: str = Field("", max_length=500)
    folder: str = Field("INBOX", max_length=200)


@router.put("/connection", dependencies=[Depends(rate_limit("mail-connect", 10, 3600, fail_open=False))])
async def connect(body: ConnectionIn, request: Request, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    """Check the details by logging in (read-only), then save them. Only mail that arrives from now on is processed."""
    _require_allowed(db, ident)
    c = _conn(db, ident)
    host, username = body.host.strip().lower(), body.username.strip()
    password = body.password if body.password.strip() else ""  # kept as typed (app passwords may contain spaces)
    if not password:
        if not c or c.host != host or c.username != username:
            raise HTTPException(400, "Enter the app password.")
        password = crypto.decrypt(c.password_enc, ma.PURPOSE)
    try:
        folder = ma.check_folder(body.folder)
        box = await run_in_threadpool(ma.open_mailbox, host, username, password, folder, ALLOW)
    except ma.MailError as e:
        raise HTTPException(400, str(e)) from None
    try:
        newest = await run_in_threadpool(ma.latest_uid, box)
    except Exception:  # noqa: BLE001
        newest = None
    finally:
        await run_in_threadpool(box.close)
    if not c:
        c = MailConnection(user_id=ident.user.id)
        db.add(c)
    c.host, c.port, c.username, c.folder = host, ma.PORT, username, folder
    c.password_enc = crypto.encrypt(password, ma.PURPOSE)
    c.uidvalidity, c.last_uid = box.uidvalidity, newest
    c.failures = c.auth_failures = 0
    c.last_error, c.disabled_at, c.disabled_reason = None, None, None
    now = datetime.now(timezone.utc)
    c.last_ok_at = c.last_checked_at = now
    c.next_check_at = now
    db.flush()
    audit(db, "user.mail_connect", request, ident.user.id, host=host)
    db.commit()
    return ma.connection_view(c)


class StateIn(BaseModel):
    enabled: bool


@router.patch("/connection")
def set_state(body: StateIn, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    c = _conn(db, ident)
    if not c:
        raise HTTPException(404, "Connect a mailbox first.")
    if body.enabled:
        _require_allowed(db, ident)
        if c.disabled_at:  # mail that arrived while it was off is left alone
            c.last_uid = None
        c.disabled_at, c.disabled_reason, c.failures, c.auth_failures = None, None, 0, 0
        c.next_check_at = datetime.now(timezone.utc)
    elif not c.disabled_at:
        c.disabled_at, c.disabled_reason = datetime.now(timezone.utc), "Switched off by you."
    db.commit()
    return ma.connection_view(c)


@router.post("/connection/check", dependencies=[Depends(rate_limit("mail-check", 30, 3600))])
def check_now(ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    _require_allowed(db, ident)
    c = _conn(db, ident)
    if not c or c.disabled_at:
        raise HTTPException(409, "Switch the mailbox on first.")
    c.next_check_at = datetime.now(timezone.utc)
    db.commit()
    return ma.connection_view(c)


@router.delete("/connection", status_code=204)
def disconnect(request: Request, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    c = _conn(db, ident)
    if c:
        audit(db, "user.mail_disconnect", request, ident.user.id, host=c.host)
        db.delete(c)
        db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------- rules
class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    from_contains: str = Field("", max_length=500)
    subject_contains: str = Field("", max_length=500)
    source: str = "attachments"
    workflow_id: str
    send_results: bool = True
    enabled: bool = True


def _own_rule(db: Session, ident: Identity, rid: str) -> MailRule:
    try:
        r = db.get(MailRule, uuid.UUID(rid))
    except ValueError:
        r = None
    if not r or r.user_id != ident.user.id:
        raise HTTPException(404, "Rule not found.")
    return r


def _apply(db: Session, ident: Identity, r: MailRule, body: RuleIn) -> None:
    if body.source not in ma.SOURCES:
        raise HTTPException(400, "Choose whether the rule works on the attachments or on the email itself.")
    try:
        w = db.get(Workflow, uuid.UUID(body.workflow_id))
    except ValueError:
        w = None
    if not w or w.user_id != ident.user.id:
        raise HTTPException(400, "Choose one of your saved workflows.")
    try:
        r.from_contains, r.subject_contains = ma.clean_terms(body.from_contains), ma.clean_terms(body.subject_contains)
        if body.enabled:
            ma.plan_for(db, ident.user, w, body.source)
    except ma.MailError as e:
        raise HTTPException(400, str(e)) from None
    r.name, r.source, r.workflow_id = wf.clean_name(body.name), body.source, w.id
    r.send_results, r.enabled = body.send_results, body.enabled


def _view(db: Session, ident: Identity, r: MailRule) -> dict:
    by_id = {w.id: w for w in _workflows(db, ident)}
    return ma.rule_view(r, by_id) | {"problem": _problem(db, ident, by_id.get(r.workflow_id), r.source)}


@router.post("/rules", status_code=201, dependencies=[Depends(rate_limit("mail-rule", 60, 3600))])
def add_rule(body: RuleIn, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    _require_allowed(db, ident)
    limit = int(ma.settings(db).get("max_rules", 10))
    count = db.scalar(select(func.count()).select_from(MailRule).where(MailRule.user_id == ident.user.id))
    if count >= limit:
        raise HTTPException(409, f"You can have up to {limit} mail rules. Delete one first.")
    r = MailRule(user_id=ident.user.id)
    _apply(db, ident, r, body)
    db.add(r)
    db.commit()
    return _view(db, ident, r)


@router.put("/rules/{rid}")
def update_rule(rid: str, body: RuleIn, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    r = _own_rule(db, ident, rid)
    if body.enabled:
        _require_allowed(db, ident)
    _apply(db, ident, r, body)
    db.commit()
    return _view(db, ident, r)


@router.delete("/rules/{rid}", status_code=204)
def delete_rule(rid: str, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    r = _own_rule(db, ident, rid)
    db.delete(r)
    db.commit()
    return Response(status_code=204)
