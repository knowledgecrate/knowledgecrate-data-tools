"""Stage 3: workflows through API keys, and signed webhooks for API jobs (SSRF guard, retries, switch-off)."""
from __future__ import annotations

import hashlib
import hmac
import json
import threading
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from sqlalchemy import select
from starlette.testclient import TestClient

from app.db import get_sessionmaker
from app.models import Job, QuotaUsage, WebhookDelivery, WebhookEndpoint, Workflow
from app.services import plans, settings_store, webfetch
from app.services import webhooks as wh
from tests.helpers import make_pdf, run_job_inline
from tests.test_admin import login, make_user
from tests.test_plans import pro

PDF = "application/pdf"


class Hook:
    """A local HTTPS-less receiver that records requests and answers with `code`."""

    def __init__(self):
        self.got: list[tuple[str, dict, bytes]] = []
        self.code = 200
        hook = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                hook.got.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
                self.send_response(hook.code)
                if hook.code in (301, 302):
                    self.send_header("Location", "http://127.0.0.1:9/elsewhere")
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *a):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/kc-hook?src=test"


@pytest.fixture
def hook(monkeypatch):
    h = Hook()
    monkeypatch.setattr(webfetch, "ALLOWED_PORTS", frozenset({80, 443, h.srv.server_address[1]}))
    yield h
    h.srv.shutdown()


@pytest.fixture
def local_ok(monkeypatch):
    """Let deliveries reach the local receiver (in production only public https addresses are allowed)."""
    monkeypatch.setattr(wh, "REQUIRE_HTTPS", False)
    monkeypatch.setattr(webfetch, "is_public", lambda ip: str(ip) == "127.0.0.1")


@pytest.fixture
def raw():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def no_queue(monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a, **k: None)


def pro_user(db, client, email="hooks@example.com"):
    u = make_user(db, email)
    plans.grant(db, u, pro(db), "month")
    db.commit()
    login(client, email)
    r = client.post("/api/v1/account/api-keys", json={"name": "server"})
    assert r.status_code == 201, r.text
    return u, {"Authorization": f"Bearer {r.json()['key']}"}


def verify(secret: str, headers: dict, body: bytes) -> bool:
    parts = dict(p.split("=", 1) for p in headers["kc-signature"].split(","))
    want = hmac.new(secret.encode(), f"{parts['t']}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, parts["v1"])


def deliver():
    return wh.deliver_due(get_sessionmaker())


def test_endpoint_rules_and_ssrf_guard(client, db, hook):
    make_user(db, "free@example.com")
    login(client, "free@example.com")
    r = client.post("/api/v1/account/webhooks", json={"url": "https://example.com/hook"})
    assert r.status_code == 403 and "paid plans" in r.json()["detail"]
    assert client.get("/api/v1/account/webhooks").json()["allowed"] is False
    client.post("/api/v1/auth/logout")
    pro_user(db, client)
    for url, msg in [("http://example.com/hook", "https://"), ("https://127.0.0.1/hook", "private or local"),
                     ("https://10.0.0.5/hook", "private or local"), ("https://[::1]/hook", "private or local"),
                     ("https://user:pw@example.com/hook", "user name"), ("https://example.com:8443/hook", "standard web ports"),
                     ("ftp://example.com/x", "https://"), (hook.url, "https://")]:
        r = client.post("/api/v1/account/webhooks", json={"url": url})
        assert r.status_code == 400 and msg in r.json()["detail"], (url, r.text)
    assert db.scalar(select(WebhookEndpoint).limit(1)) is None


def test_signed_ping_and_api_job_events(client, raw, db, hook, local_ok):
    u, H = pro_user(db, client)
    r = client.post("/api/v1/account/webhooks", json={"url": hook.url})
    assert r.status_code == 201, r.text
    secret, ep_id = r.json()["secret"], r.json()["endpoint"]["id"]
    assert secret.startswith("whsec_")
    stored = db.get(WebhookEndpoint, uuid.UUID(ep_id))
    assert secret not in stored.secret_enc  # encrypted at rest
    # test event, signed
    d = client.post(f"/api/v1/account/webhooks/{ep_id}/test").json()
    assert d["status"] == "sent" and d["last_status_code"] == 200
    path, headers, body = hook.got[-1]
    assert path == "/kc-hook?src=test" and headers["kc-event"] == "ping" and verify(secret, headers, body)
    assert not verify("whsec_wrong", headers, body)

    # an API job: the worker records the event, the API sends it
    files = [("files", ("a.pdf", make_pdf(1), PDF)), ("files", ("b.pdf", make_pdf(2), PDF))]
    jr = raw.post("/api/v1/jobs", headers=H, data={"tool": "merge-pdf", "options": "{}"}, files=files)
    assert jr.status_code == 201, jr.text
    jid, token = jr.json()["job"]["id"], jr.json()["retrieval_token"]
    run_job_inline(jid)
    assert db.execute(select(WebhookDelivery.status).where(WebhookDelivery.job_id == uuid.UUID(jid))).scalar_one() == "pending"
    assert deliver() == 1
    path, headers, body = hook.got[-1]
    msg = json.loads(body)
    assert headers["kc-event"] == "job.completed" and verify(secret, headers, body)
    assert msg["job"]["id"] == jid and msg["job"]["state"] == "COMPLETED" and msg["job"]["outputs"][0]["name"] == "merged.pdf"
    assert token not in body.decode() and "retrieval" not in body.decode()
    # the key downloads the output named in the event
    out = msg["job"]["outputs"][0]["id"]
    assert raw.get(f"/api/v1/jobs/{jid}/files/{out}", headers=H).content.startswith(b"%PDF")
    assert deliver() == 0  # sent once

    # a failed API job sends job.failed; website jobs send nothing
    jr = raw.post("/api/v1/jobs", headers=H, data={"tool": "extract-pages", "options": json.dumps({"pages": "9"})},
                  files=[("files", ("c.pdf", make_pdf(1), PDF))])
    run_job_inline(jr.json()["job"]["id"])
    deliver()
    assert json.loads(hook.got[-1][2])["event"] == "job.failed"
    n = len(hook.got)
    wr = client.post("/api/v1/jobs", data={"tool": "merge-pdf", "options": "{}"}, files=files)
    run_job_inline(wr.json()["job"]["id"])
    assert deliver() == 0 and len(hook.got) == n

    # a new secret replaces the old one
    new = client.post(f"/api/v1/account/webhooks/{ep_id}/secret").json()["secret"]
    client.post(f"/api/v1/account/webhooks/{ep_id}/test")
    assert verify(new, hook.got[-1][1], hook.got[-1][2]) and not verify(secret, hook.got[-1][1], hook.got[-1][2])
    listing = client.get("/api/v1/account/webhooks").json()
    assert listing["endpoints"][0]["url"] == hook.url and "secret" not in json.dumps(listing)
    assert client.get("/api/v1/auth/export").json()["webhooks"][0]["url"] == hook.url
    # API keys can't manage webhooks
    assert raw.get("/api/v1/account/webhooks", headers=H).status_code == 403


def test_retries_redirects_switch_off_and_retention(client, raw, db, hook, local_ok):
    _, H = pro_user(db, client)
    ep_id = client.post("/api/v1/account/webhooks", json={"url": hook.url}).json()["endpoint"]["id"]
    ep = db.get(WebhookEndpoint, uuid.UUID(ep_id))
    d = WebhookDelivery(endpoint_id=ep.id, event="job.completed", payload={"event": "job.completed", "job": {}})
    db.add(d)
    db.commit()
    hook.code = 500
    for i in range(6):
        db.execute(WebhookDelivery.__table__.update().values(next_attempt_at=datetime.now(timezone.utc)))
        db.commit()
        assert deliver() == 1
        db.refresh(d)
        if i < 5:
            assert d.status == "pending" and d.attempts == i + 1 and d.last_error == "HTTP 500"
            assert d.next_attempt_at > datetime.now(timezone.utc) + timedelta(seconds=wh.BACKOFF[i] - 5)
    assert d.status == "failed" and d.attempts == 6
    db.refresh(ep)
    assert ep.consecutive_failures == 1 and ep.disabled_at is None
    # redirects are not followed
    hook.code = 302
    r = client.post(f"/api/v1/account/webhooks/{ep_id}/test").json()
    assert r["status"] == "failed" and r["last_error"] == "redirects are not followed"
    # switched off after too many failures in a row; nothing is sent while off
    ep.consecutive_failures = wh.DISABLE_AFTER - 1
    d2 = WebhookDelivery(endpoint_id=ep.id, event="job.failed", payload={"event": "job.failed", "job": {}}, attempts=len(wh.BACKOFF))
    db.add(d2)
    db.commit()
    hook.code = 500
    deliver()
    db.refresh(ep)
    assert ep.disabled_at is not None and "Switched off" in ep.disabled_reason
    d3 = WebhookDelivery(endpoint_id=ep.id, event="job.completed", payload={"event": "job.completed", "job": {}})
    db.add(d3)
    db.commit()
    n = len(hook.got)
    deliver()
    db.refresh(d3)
    assert d3.status == "skipped" and len(hook.got) == n
    assert client.patch(f"/api/v1/account/webhooks/{ep_id}", json={"enabled": True}).json()["enabled"] is True
    # an address that now resolves to a private network is refused at delivery time
    import app.services.webfetch as wf_mod
    wf_mod.is_public = lambda ip: False  # monkeypatch fixture restores it
    d4 = WebhookDelivery(endpoint_id=ep.id, event="job.completed", payload={"event": "job.completed", "job": {}})
    db.add(d4)
    db.commit()
    n = len(hook.got)
    deliver()
    db.refresh(d4)
    assert "private or local" in d4.last_error and len(hook.got) == n
    # deliveries are kept 7 days
    db.execute(WebhookDelivery.__table__.update().values(created_at=datetime.now(timezone.utc) - timedelta(days=8)))
    db.commit()
    from app.worker.tasks import cleanup
    cleanup.run()
    db.expire_all()
    assert db.scalar(select(WebhookDelivery).limit(1)) is None
    assert client.delete(f"/api/v1/account/webhooks/{ep_id}").status_code == 204


def test_workflows_with_api_keys(client, raw, db, hook, local_ok):
    u, H = pro_user(db, client)
    client.post("/api/v1/account/webhooks", json={"url": hook.url})
    steps = [{"tool": "watermark-pdf", "options": {"text": "API"}}, {"tool": "protect-pdf", "options": {}}]
    w = client.post("/api/v1/me/workflows", json={"name": "Seal", "steps": steps})
    assert w.status_code == 201, w.text
    wid = w.json()["id"]
    # keys list and run workflows, but don't change them
    assert raw.get("/api/v1/me/workflows", headers=H).json()["workflows"][0]["id"] == wid
    assert raw.post("/api/v1/me/workflows", headers=H, json={"name": "x", "steps": steps}).status_code == 403
    assert raw.delete(f"/api/v1/me/workflows/{wid}", headers=H).status_code == 403
    # a saved workflow, with the password for step 2
    f = [("files", ("in.pdf", make_pdf(2), PDF))]
    r = raw.post(f"/api/v1/workflows/{wid}/run", headers=H, data={"passwords": json.dumps({"2": "api-pass-123"})}, files=f)
    assert r.status_code == 201, r.text
    jid = r.json()["job"]["id"]
    assert r.json()["job"]["tool_name"] == "Seal"
    run_job_inline(jid)
    j = raw.get(f"/api/v1/jobs/{jid}", headers=H).json()
    assert j["state"] == "COMPLETED", j["error"]
    job = db.get(Job, uuid.UUID(jid))
    db.refresh(job)
    assert job.api_key_id is not None and "api-pass-123" not in json.dumps(job.options)
    deliver()
    msg = json.loads(hook.got[-1][2])
    assert msg["event"] == "job.completed" and msg["job"]["tool"] == "workflow" and msg["job"]["tool_name"] == "Seal"
    # without the password the step is refused, before any upload is kept
    r = raw.post(f"/api/v1/workflows/{wid}/run", headers=H, files=f)
    assert r.status_code == 400 and "Password" in r.json()["detail"]
    assert raw.post(f"/api/v1/workflows/{wid}/run", headers=H, data={"passwords": "[1]"}, files=f).status_code == 400
    # an ad-hoc chain through the API counts against the API allowance
    r = raw.post("/api/v1/workflows/run", headers=H, data={"steps": json.dumps([{"tool": "compress-pdf", "options": {}}])},
                 files=[("files", (f"d{i}.pdf", make_pdf(1), PDF)) for i in range(3)])
    assert r.status_code == 201, r.text
    used = db.execute(select(QuotaUsage.accepted_jobs).where(QuotaUsage.subject_type == "api")).scalar_one()
    assert used == 1 + 3
    # someone else's workflow id is not found
    other = make_user(db, "other@example.com")
    ow = Workflow(user_id=other.id, name="theirs", steps=steps)
    db.add(ow)
    db.commit()
    assert raw.post(f"/api/v1/workflows/{ow.id}/run", headers=H, files=f).status_code == 404
