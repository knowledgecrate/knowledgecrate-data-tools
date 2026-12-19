"""Account → Webhooks: where to send events for jobs made with the user's API keys.

Managed only from a signed-in browser session (outside deps.API_PATHS, like API keys). The signing
secret is shown once, when an endpoint is added or its secret is replaced.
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
from app.models import WebhookDelivery, WebhookEndpoint
from app.services import crypto
from app.services import webhooks as wh
from app.services.ratelimit import rate_limit

router = APIRouter(prefix="/api/v1/account/webhooks", tags=["webhooks"])


def _own(db: Session, ident: Identity, eid: str) -> WebhookEndpoint:
    try:
        ep = db.get(WebhookEndpoint, uuid.UUID(eid))
    except ValueError:
        ep = None
    if not ep or ep.user_id != ident.user.id:
        raise HTTPException(404, "Webhook not found.")
    return ep


def _require_allowed(db: Session, ident: Identity) -> None:
    if not wh.allowed(db, ident.user):
        raise HTTPException(403, "Webhooks are part of paid plans with API access.")


@router.get("")
def list_webhooks(ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    eps = db.execute(select(WebhookEndpoint).where(WebhookEndpoint.user_id == ident.user.id)
                     .order_by(WebhookEndpoint.created_at)).scalars().all()
    recent = db.execute(select(WebhookDelivery).where(WebhookDelivery.endpoint_id.in_([e.id for e in eps]))
                        .order_by(WebhookDelivery.id.desc()).limit(20)).scalars().all() if eps else []
    return {"endpoints": [wh.endpoint_view(e) for e in eps], "deliveries": [wh.delivery_view(d) for d in recent],
            "allowed": wh.allowed(db, ident.user), "max_endpoints": wh.MAX_ENDPOINTS, "events": list(wh.EVENTS)}


class EndpointIn(BaseModel):
    url: str = Field(min_length=10, max_length=500)


@router.post("", status_code=201, dependencies=[Depends(rate_limit("webhook-create", 10, 3600, fail_open=False))])
async def add_webhook(body: EndpointIn, request: Request, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    _require_allowed(db, ident)
    count = db.scalar(select(func.count()).select_from(WebhookEndpoint).where(WebhookEndpoint.user_id == ident.user.id))
    if count >= wh.MAX_ENDPOINTS:
        raise HTTPException(409, f"You can have at most {wh.MAX_ENDPOINTS} webhooks. Delete one first.")
    try:
        url = await run_in_threadpool(wh.check_url, body.url)
    except wh.WebhookError as e:
        raise HTTPException(400, str(e)) from None
    secret = wh.new_secret()
    ep = WebhookEndpoint(user_id=ident.user.id, url=url, secret_enc=crypto.encrypt(secret, wh.PURPOSE))
    db.add(ep)
    db.flush()
    audit(db, "user.webhook_create", request, ident.user.id, webhook=str(ep.id))
    db.commit()
    return {"secret": secret, "endpoint": wh.endpoint_view(ep)}


@router.post("/{eid}/test", dependencies=[Depends(rate_limit("webhook-test", 20, 3600))])
async def test_webhook(eid: str, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    _require_allowed(db, ident)
    ep = _own(db, ident, eid)
    if ep.disabled_at:
        raise HTTPException(409, "Switch this webhook on first.")
    d = await run_in_threadpool(wh.ping, db, ep)
    db.commit()
    return wh.delivery_view(d)


@router.post("/{eid}/secret", dependencies=[Depends(rate_limit("webhook-create", 10, 3600, fail_open=False))])
def roll_secret(eid: str, request: Request, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    ep = _own(db, ident, eid)
    secret = wh.new_secret()
    ep.secret_enc = crypto.encrypt(secret, wh.PURPOSE)
    audit(db, "user.webhook_secret", request, ident.user.id, webhook=str(ep.id))
    db.commit()
    return {"secret": secret, "endpoint": wh.endpoint_view(ep)}


class StateIn(BaseModel):
    enabled: bool


@router.patch("/{eid}")
def set_state(eid: str, body: StateIn, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    ep = _own(db, ident, eid)
    if body.enabled:
        _require_allowed(db, ident)
        ep.disabled_at, ep.disabled_reason, ep.consecutive_failures = None, None, 0
    elif not ep.disabled_at:
        ep.disabled_at, ep.disabled_reason = datetime.now(timezone.utc), "Switched off by you."
    db.commit()
    return wh.endpoint_view(ep)


@router.delete("/{eid}", status_code=204)
def delete_webhook(eid: str, request: Request, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    ep = _own(db, ident, eid)
    audit(db, "user.webhook_delete", request, ident.user.id, webhook=str(ep.id))
    db.delete(ep)
    db.commit()
    return Response(status_code=204)
