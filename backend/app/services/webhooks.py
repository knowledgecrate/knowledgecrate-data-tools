"""Webhooks: tell the user's own server when a job made with their API key finishes.

* The worker (no internet) only records a delivery row in the same transaction that finishes the job.
* The API (which has outbound access) sends due deliveries from a background loop. Each request goes
  through the same SSRF guard as Web page to PDF (services/webfetch.py): https on 443, every resolved
  address public, connection pinned to the checked address, certificate verified, no redirects followed.
* Each request is signed: header `KC-Signature: t=<unix time>,v1=<hex HMAC-SHA256(secret, "<t>.<body>")>`.
  The secret is shown to the user once and stored encrypted (it must be readable to sign).
* Retries: after 1 min, 5 min, 30 min, 2 h and 6 h (6 attempts). An endpoint is switched off after
  20 deliveries in a row have failed for good; the owner can switch it on again.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import ipaddress
import json
import logging
import ssl
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FileRole, Job, User, WebhookDelivery, WebhookEndpoint
from app.services import crypto, plans, settings_store, webfetch

log = logging.getLogger("kc.webhooks")

PURPOSE = "webhook-secret"
SECRET_PREFIX = "whsec_"
MAX_ENDPOINTS = 3
TIMEOUT = 10
BACKOFF = (60, 300, 1800, 7200, 21600)  # seconds before attempts 2..6
DISABLE_AFTER = 20
REQUIRE_HTTPS = True  # tests turn this off for a local server
USER_AGENT = "KnowledgeCrate-Webhooks/1.0 (+https://knowledgecrate.in/developers)"
EVENTS = ("job.completed", "job.failed")


class WebhookError(ValueError):
    """User-facing reason."""


def allowed(db: Session, user: User | None) -> bool:
    if not user or not user.email_verified_at:
        return False
    cfg = settings_store.get(db, "api")
    if not cfg.get("enabled", True):
        return False
    ent = plans.entitlements(db, user)
    if ent["api_daily_jobs"] <= 0:
        return False
    return bool(cfg.get("webhooks_free" if ent["plan"] == "free" else "webhooks_paid", False))


def check_url(url: str, allow: Callable[[ipaddress._BaseAddress], bool] | None = None) -> str:
    allow = allow or webfetch.is_public
    url = url.strip()
    if len(url) > 500:
        raise WebhookError("That address is too long.")
    try:
        scheme, host, port = webfetch.check_url(url)
        if REQUIRE_HTTPS and scheme != "https":
            raise WebhookError("Webhook addresses must start with https://.")
        if "#" in url:
            raise WebhookError("Leave out the # part of the address.")
        webfetch.resolve(host, port, allow)
    except webfetch.FetchError as e:
        raise WebhookError(str(e)) from None
    return url


def new_secret() -> str:
    from app.security import new_token

    return SECRET_PREFIX + new_token()


def secret_of(ep: WebhookEndpoint) -> str:
    return crypto.decrypt(ep.secret_enc, PURPOSE)


def sign(secret: str, ts: int, body: bytes) -> str:
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


def job_payload(job: Job) -> dict:
    """What the user's server receives about the job (never a retrieval token or a password)."""
    from app.tools.registry import TOOLS_BY_SLUG

    if job.tool_slug == "workflow":
        name = str(job.options.get("name") or "Workflow")
    else:
        t = TOOLS_BY_SLUG.get(job.tool_slug)
        name = t.name if t else job.tool_slug
    done = job.state.value == "COMPLETED"
    return {
        "id": str(job.id), "tool": job.tool_slug, "tool_name": name, "state": job.state.value,
        "error": job.error_message, "note": job.result_note if done else None,
        "outputs": [{"id": str(f.id), "name": f.original_name, "size": f.size_bytes, "mime": f.mime_type}
                    for f in sorted(job.files, key=lambda f: f.position) if f.role == FileRole.OUTPUT and done] if done else [],
        "created_at": job.created_at.isoformat(),
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "expires_at": job.expires_at.isoformat(),
    }


def queue_for_job(db: Session, job: Job) -> int:
    """Worker: record a delivery for each active endpoint when an API job finishes (same transaction)."""
    if not job.api_key_id or not job.user_id or job.state.value not in ("COMPLETED", "FAILED"):
        return 0
    eps = db.execute(select(WebhookEndpoint).where(WebhookEndpoint.user_id == job.user_id,
                                                   WebhookEndpoint.disabled_at.is_(None))).scalars().all()
    if not eps:
        return 0
    if not allowed(db, db.get(User, job.user_id)):
        return 0
    db.flush()  # outputs need their ids
    db.expire(job, ["files"])  # the worker adds output rows directly, not through job.files
    event = "job.completed" if job.state.value == "COMPLETED" else "job.failed"
    for ep in eps:
        db.add(WebhookDelivery(endpoint_id=ep.id, job_id=job.id, event=event,
                               payload={"event": event, "job": job_payload(job)}))
    return len(eps)


def _post(url: str, body: bytes, headers: dict, allow) -> int:
    """One POST through the SSRF guard. Returns the HTTP status; raises WebhookError with a short reason."""
    allow = allow or webfetch.is_public
    try:
        scheme, host, port = webfetch.check_url(url)
        if REQUIRE_HTTPS and scheme != "https":
            raise WebhookError("not https")
        ip = webfetch.resolve(host, port, allow)
    except webfetch.FetchError as e:
        raise WebhookError(str(e)) from None
    cls = webfetch._PinnedHTTPS if scheme == "https" else webfetch._PinnedHTTP
    conn = cls(ip, host, port, timeout=TIMEOUT)
    u = urlsplit(url)
    path = (u.path or "/") + (f"?{u.query}" if u.query else "")
    try:
        conn.request("POST", path, body=body, headers={"Host": u.netloc, "User-Agent": USER_AGENT,
                                                       "Content-Type": "application/json", "Connection": "close", **headers})
        resp = conn.getresponse()
        resp.read(4096)  # the answer's content is ignored
        return resp.status
    except ssl.SSLCertVerificationError:
        raise WebhookError("certificate not valid") from None
    except (OSError, http.client.HTTPException, ssl.SSLError) as e:
        raise WebhookError("timed out" if isinstance(e, TimeoutError) else "could not connect") from None
    finally:
        conn.close()


def _send(ep: WebhookEndpoint, d: WebhookDelivery, allow) -> tuple[bool, int | None, str | None]:
    body = json.dumps({"delivery_id": d.id, **d.payload, "sent_at": datetime.now(timezone.utc).isoformat()},
                      separators=(",", ":")).encode()
    ts = int(time.time())
    headers = {"KC-Event": d.event, "KC-Delivery": str(d.id), "KC-Signature": sign(secret_of(ep), ts, body)}
    try:
        code = _post(ep.url, body, headers, allow)
    except WebhookError as e:
        return False, None, str(e)[:200]
    if 200 <= code < 300:
        return True, code, None
    return False, code, ("redirects are not followed" if 300 <= code < 400 else f"HTTP {code}")


def attempt(db: Session, d: WebhookDelivery, allow=None) -> None:
    """Send one delivery now and record the outcome (caller commits)."""
    ep = db.get(WebhookEndpoint, d.endpoint_id)
    now = datetime.now(timezone.utc)
    if not ep or ep.disabled_at:
        d.status, d.last_error = "skipped", "endpoint switched off"
        return
    ok, code, err = _send(ep, d, allow)
    d.attempts += 1
    d.last_status_code, d.last_error = code, err
    if ok:
        d.status, d.delivered_at = "sent", now
        ep.consecutive_failures, ep.last_success_at = 0, now
        return
    if d.attempts <= len(BACKOFF) and d.event != "ping":
        d.next_attempt_at = now + timedelta(seconds=BACKOFF[d.attempts - 1])
        return
    d.status = "failed"
    if d.event != "ping":
        ep.consecutive_failures += 1
        if ep.consecutive_failures >= DISABLE_AFTER:
            ep.disabled_at = now
            ep.disabled_reason = f"Switched off after {DISABLE_AFTER} failed deliveries in a row."


def deliver_due(SessionLocal, limit: int = 25, allow=None) -> int:
    """API background loop: send deliveries that are due. Rows are locked one at a time
    (SKIP LOCKED), so several API processes never send the same delivery twice."""
    sent = 0
    for _ in range(limit):
        with SessionLocal() as db:
            d = db.execute(select(WebhookDelivery).where(
                WebhookDelivery.status == "pending", WebhookDelivery.next_attempt_at <= datetime.now(timezone.utc))
                .order_by(WebhookDelivery.next_attempt_at).limit(1).with_for_update(skip_locked=True)).scalar_one_or_none()
            if not d:
                break
            try:
                attempt(db, d, allow)
            except Exception:  # noqa: BLE001 - never let one bad row stop the loop
                log.exception("webhook delivery %s crashed", d.id)
                d.status, d.last_error = "failed", "internal error"
            db.commit()
            sent += 1
    return sent


def ping(db: Session, ep: WebhookEndpoint, allow=None) -> WebhookDelivery:
    """Send a test event right away (from Account → Webhooks)."""
    d = WebhookDelivery(endpoint_id=ep.id, event="ping", payload={"event": "ping", "message": "Test from KnowledgeCrate"})
    db.add(d)
    db.flush()
    attempt(db, d, allow)
    return d


def delivery_view(d: WebhookDelivery) -> dict:
    return {"id": d.id, "endpoint_id": str(d.endpoint_id), "event": d.event, "job_id": str(d.job_id) if d.job_id else None,
            "status": d.status, "attempts": d.attempts, "last_status_code": d.last_status_code, "last_error": d.last_error,
            "created_at": d.created_at.isoformat(), "delivered_at": d.delivered_at.isoformat() if d.delivered_at else None,
            "next_attempt_at": d.next_attempt_at.isoformat() if d.status == "pending" else None}


def endpoint_view(ep: WebhookEndpoint) -> dict:
    return {"id": str(ep.id), "url": ep.url, "created_at": ep.created_at.isoformat(),
            "enabled": ep.disabled_at is None, "disabled_reason": ep.disabled_reason,
            "consecutive_failures": ep.consecutive_failures,
            "last_success_at": ep.last_success_at.isoformat() if ep.last_success_at else None}
