"""Admin MFA, roles, IP rules, sessions, email (SMTP/templates/notifications), system tools, SEO, themes."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.models import AuditLog, IPRule, UserSession, Tool
from app.security import ip_hash
from app.services import crypto, logbuffer, settings_store, totp
from tests.helpers import enroll_mfa, next_code
from tests.test_admin import PW, admin_login, login, make_user



def tc_hash():
    return ip_hash("testclient")  # Starlette's TestClient peer address


# ------------------------------------------------------------------ primitives
def test_totp_rfc6238_vectors():
    import hashlib

    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # base32("12345678901234567890")
    for t, want in [(59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"), (1234567890, "89005924"),
                    (2000000000, "69279037"), (20000000000, "65353130")]:
        assert totp.code_at(secret, t, digits=8, digest=hashlib.sha1) == want


def test_totp_window_and_replay():
    s = totp.new_secret()
    now = 1_700_000_000
    step = totp.verify(s, totp.code_at(s, now), None, now=now)
    assert step == now // 30
    assert totp.verify(s, totp.code_at(s, now), step, now=now) is None  # same code twice: refused
    assert totp.verify(s, totp.code_at(s, now - 30), None, now=now) is not None  # one step of clock drift
    assert totp.verify(s, totp.code_at(s, now - 90), None, now=now) is None
    assert totp.verify(s, "12345", None, now=now) is None


def test_crypto_roundtrip_and_tamper():
    tok = crypto.encrypt("hello", "p1")
    assert crypto.decrypt(tok, "p1") == "hello"
    with pytest.raises(Exception):
        crypto.decrypt(tok, "p2")  # different purpose = different key
    with pytest.raises(Exception):
        crypto.decrypt(tok[:-4] + "AAAA", "p1")


# ------------------------------------------------------------------ MFA
def test_admin_needs_mfa_then_login_requires_code(client, db):
    make_user(db, "root@example.com", super_admin=True)
    login(client, "root@example.com")
    r = client.get("/api/v1/admin/overview")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "mfa_setup_required"
    assert client.get("/api/v1/auth/me").json()["mfa_enabled"] is False
    secret = enroll_mfa(client, PW)
    assert client.get("/api/v1/admin/overview").status_code == 200
    assert db.execute(select(AuditLog).where(AuditLog.action == "auth.mfa_enabled")).first()
    stored = db.execute(select(UserSession.mfa_verified_at)).scalars().all()
    assert any(stored)

    client.post("/api/v1/auth/logout")
    r = client.post("/api/v1/auth/login", json={"email": "root@example.com", "password": PW})
    assert r.status_code == 200 and r.json() == {"mfa_required": True}
    assert client.get("/api/v1/auth/me").json() is None  # no session until the code is checked
    assert client.post("/api/v1/auth/mfa/verify", json={"code": "000000"}).status_code == 400
    r = client.post("/api/v1/auth/mfa/verify", json={"code": next_code(secret)})
    assert r.status_code == 200 and r.json()["mfa_enabled"]
    assert client.get("/api/v1/admin/overview").status_code == 200


def test_secret_is_encrypted_at_rest(client, db):
    from app.models import User

    make_user(db, "a@example.com")
    login(client, "a@example.com")
    secret = enroll_mfa(client, PW)
    db.expire_all()
    u = db.execute(select(User)).scalar_one()
    assert secret not in (u.mfa_secret_enc or "") and u.mfa_secret_enc.startswith("v1:")


def test_recovery_code_single_use_and_attempt_limit(client, db):
    make_user(db, "a@example.com")
    login(client, "a@example.com")
    enroll_mfa(client, PW)
    code = client.recovery_codes[0]
    client.post("/api/v1/auth/logout")
    client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": PW})
    assert client.post("/api/v1/auth/mfa/verify", json={"code": code.upper()}).status_code == 200
    assert client.get("/api/v1/auth/mfa/status").json()["recovery_codes_left"] == 9
    client.post("/api/v1/auth/logout")
    client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": PW})
    for _ in range(5):
        assert client.post("/api/v1/auth/mfa/verify", json={"code": code}).status_code == 400  # already used
    # challenge exhausted: even a valid recovery code needs a fresh sign-in
    r = client.post("/api/v1/auth/mfa/verify", json={"code": client.recovery_codes[1]})
    assert r.status_code == 400 and "sign in again" in r.json()["detail"]


def test_magic_link_also_asks_for_code(client, db, outbox):
    import re

    make_user(db, "a@example.com")
    login(client, "a@example.com")
    secret = enroll_mfa(client, PW)
    client.post("/api/v1/auth/logout")
    client.post("/api/v1/auth/magic-link", json={"email": "a@example.com"})
    tok = re.search(r"token=([\w-]+)", outbox[-1][2]).group(1)
    assert client.post("/api/v1/auth/magic-link/consume", json={"token": tok}).json() == {"mfa_required": True}
    assert client.post("/api/v1/auth/mfa/verify", json={"code": next_code(secret)}).status_code == 200


def test_enabling_signs_out_other_sessions(client, db):
    from app.main import app
    from tests.conftest import Client

    make_user(db, "a@example.com")
    login(client, "a@example.com")
    with Client(app) as other:
        login(other, "a@example.com")
        enroll_mfa(client, PW)
        assert other.get("/api/v1/auth/me").json() is None
    assert client.get("/api/v1/auth/me").json()["email"] == "a@example.com"


def test_disable_needs_password_and_code_and_blocks_admin(client, db, outbox):
    make_user(db, "adm@example.com", role="admin")
    secret = admin_login(client, "adm@example.com")
    assert client.post("/api/v1/auth/mfa/disable", json={"password": "wrong", "code": next_code(secret)}).status_code == 400
    assert client.post("/api/v1/auth/mfa/disable", json={"password": PW, "code": "000000"}).status_code == 400
    assert client.post("/api/v1/auth/mfa/disable", json={"password": PW, "code": next_code(secret)}).status_code == 200
    assert client.get("/api/v1/admin/overview").json()["detail"]["code"] == "mfa_setup_required"
    assert any("turned off" in s for _, s, *_ in outbox)


def test_super_admin_can_reset_someone_elses_mfa(client, db, outbox):
    from app.main import app
    from tests.conftest import Client

    target = make_user(db, "lost@example.com")
    make_user(db, "root@example.com", super_admin=True)
    with Client(app) as t:
        login(t, "lost@example.com")
        enroll_mfa(t, PW)
    admin_login(client, "root@example.com")
    assert client.post(f"/api/v1/admin/users/{target.id}/mfa/reset").status_code == 200
    db.expire_all()
    assert target.mfa_enabled_at is None
    # the user can now sign in with just the password
    with Client(app) as t:
        r = t.post("/api/v1/auth/login", json={"email": "lost@example.com", "password": PW})
        assert r.json().get("mfa_required") is None


def test_only_super_admin_resets_mfa(client, db):
    target = make_user(db, "x@example.com")
    make_user(db, "adm@example.com", role="admin")
    admin_login(client, "adm@example.com")
    assert client.post(f"/api/v1/admin/users/{target.id}/mfa/reset").status_code == 403


# ------------------------------------------------------------------ roles
def test_custom_role_lifecycle(client, db):
    from app.main import app
    from tests.conftest import Client

    make_user(db, "root@example.com", super_admin=True)
    helper = make_user(db, "helper@example.com")
    admin_login(client, "root@example.com")
    assert client.post("/api/v1/admin/roles", json={"name": "seo-team", "permissions": ["nope"]}).status_code == 400
    r = client.post("/api/v1/admin/roles", json={"name": "seo-team", "description": "SEO", "permissions": ["seo.manage", "dashboard.view"]})
    assert r.status_code == 201
    rid = r.json()["id"]
    assert client.patch(f"/api/v1/admin/users/{helper.id}", json={"roles": ["seo-team", "auditor"]}).status_code == 200
    with Client(app) as h:
        admin_login(h, "helper@example.com")
        assert h.get("/api/v1/admin/seo").status_code == 200
        assert h.get("/api/v1/admin/audit").status_code == 200  # from auditor
        assert h.get("/api/v1/admin/users").status_code == 200  # auditor has users.view
        assert h.post("/api/v1/admin/roles", json={"name": "x1"}).status_code == 403
    assert client.patch(f"/api/v1/admin/roles/{rid}", json={"permissions": ["dashboard.view"]}).json()["permissions"] == ["dashboard.view"]
    builtin = next(x for x in client.get("/api/v1/admin/roles").json() if x["name"] == "editor")
    assert client.delete(f"/api/v1/admin/roles/{builtin['id']}").status_code == 400
    assert client.delete(f"/api/v1/admin/roles/{rid}").status_code == 204
    assert {p["code"] for p in client.get("/api/v1/admin/permissions").json()} >= {"security.manage", "system.view", "seo.manage"}


# ------------------------------------------------------------------ IP rules
def test_ip_rules_logic():
    import ipaddress

    from app.services.iprules import Rule, decide_from

    rules = [Rule(1, ipaddress.ip_network("203.0.113.0/24"), None, "block", None),
             Rule(2, ipaddress.ip_network("203.0.113.7/32"), None, "allow", None),
             Rule(3, None, "ab" * 32, "block", None)]
    assert decide_from(rules, "203.0.113.9", "x") == "block"
    assert decide_from(rules, "203.0.113.7", "x") == "allow"  # allow beats block
    assert decide_from(rules, "198.51.100.1", "ab" * 32) == "block"
    assert decide_from(rules, "2001:db8::1", "x") is None


def test_block_rule_enforced_on_api(client, db):
    db.add(IPRule(ip_hash=tc_hash(), action="block", reason="test"))
    db.commit()
    r = client.get("/api/v1/catalogue")
    assert r.status_code == 403 and "blocked" in r.json()["detail"]
    assert client.get("/api/v1/health/live").status_code == 200


def test_expired_block_rule_ignored(client, db):
    db.add(IPRule(ip_hash=tc_hash(), action="block", expires_at=datetime(2020, 1, 1, tzinfo=timezone.utc)))
    db.commit()
    assert client.get("/api/v1/catalogue").status_code == 200


def test_admin_cannot_lock_themselves_out(client, db):
    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    me = client.get("/api/v1/admin/ip-rules").json()["your_ip_hash"]
    assert client.post("/api/v1/admin/ip-rules", json={"target": me, "action": "block"}).status_code == 400
    assert client.post("/api/v1/admin/ip-rules", json={"target": "0.0.0.0/0", "action": "block"}).status_code == 400
    assert client.post("/api/v1/admin/ip-rules", json={"target": "not an ip", "action": "block"}).status_code == 400
    r = client.post("/api/v1/admin/ip-rules", json={"target": "203.0.113.0/24", "action": "block", "expires_in_hours": 24})
    assert r.status_code == 201 and r.json()["target"] == "203.0.113.0/24"
    # admin allow list needs an allow rule covering me first
    assert client.put("/api/v1/admin/settings/security", json={"admin_ip_allowlist": True}).status_code == 400
    allow = client.post("/api/v1/admin/ip-rules", json={"target": me, "action": "allow"}).json()
    assert client.put("/api/v1/admin/settings/security", json={"admin_ip_allowlist": True}).status_code == 200
    assert client.get("/api/v1/admin/overview").status_code == 200
    assert client.delete(f"/api/v1/admin/ip-rules/{allow['id']}").status_code == 400


def test_admin_allowlist_blocks_other_networks(client, db):
    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    settings_store.put(db, "security", {"admin_ip_allowlist": True})
    db.commit()
    r = client.get("/api/v1/admin/overview")
    assert r.status_code == 403 and "approved networks" in r.json()["detail"]
    assert client.get("/api/v1/catalogue").status_code == 200  # public site unaffected


# ------------------------------------------------------------------ sessions
def test_admin_revokes_another_users_sessions(client, db):
    from app.main import app
    from tests.conftest import Client

    target = make_user(db, "u@example.com")
    make_user(db, "root@example.com", super_admin=True)
    with Client(app) as t:
        login(t, "u@example.com")
        admin_login(client, "root@example.com")
        sessions = client.get(f"/api/v1/admin/users/{target.id}/sessions").json()
        assert len(sessions) == 1 and "user_agent" in sessions[0]
        assert client.delete(f"/api/v1/admin/users/{target.id}/sessions").json()["revoked"] == 1
        assert t.get("/api/v1/auth/me").json() is None


# ------------------------------------------------------------------ email
def test_templates_validated_saved_and_reset(client, db):
    from app.services import email

    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    assert client.put("/api/v1/admin/email/templates/verify_email", json={"subject": "Code", "body": "no code here"}).status_code == 400
    assert client.put("/api/v1/admin/email/templates/verify_email", json={"subject": "Code", "body": "$code $secret"}).status_code == 400
    assert client.put("/api/v1/admin/email/templates/nope", json={"subject": "a", "body": "b"}).status_code == 404
    assert client.put("/api/v1/admin/email/templates/verify_email", json={"subject": "Your code", "body": "Use $code now"}).status_code == 200
    assert email.render(db, "verify_email", code="111222") == ("Your code", "Use 111222 now")
    p = client.post("/api/v1/admin/email/templates/verify_email/preview", json={"subject": "S", "body": "Code $code"}).json()
    assert p["body"] == "Code 123456" and p["problems"] == []
    assert next(t for t in client.get("/api/v1/admin/email/templates").json() if t["key"] == "verify_email")["customised"]
    assert client.delete("/api/v1/admin/email/templates/verify_email").status_code == 204
    assert email.render(db, "verify_email", code="1")[0] == email.DEFAULT_TEMPLATES["verify_email"][0]


def test_smtp_settings_super_admin_only_and_password_hidden(client, db):
    from app.main import app
    from app.services import email
    from tests.conftest import Client

    make_user(db, "root@example.com", super_admin=True)
    make_user(db, "adm@example.com", role="admin")
    with Client(app) as a:
        admin_login(a, "adm@example.com")
        assert a.get("/api/v1/admin/email/smtp").status_code == 200
        assert a.put("/api/v1/admin/email/smtp", json={"host": "smtp.example.com"}).status_code == 403
    admin_login(client, "root@example.com")
    body = {"host": "127.0.0.1", "port": 1, "username": "mailer", "password": "s3cret-pw", "security": "starttls",
            "mail_from": "KC <no-reply@example.com>"}
    r = client.put("/api/v1/admin/email/smtp", json=body)
    assert r.status_code == 200 and r.json()["password_set"] and "s3cret" not in r.text and r.json()["source"] == "admin"
    assert email.smtp_config(db)["password"] == "s3cret-pw"
    assert client.put("/api/v1/admin/email/smtp", json={**body, "security": "none"}).status_code == 400
    assert client.put("/api/v1/admin/email/smtp", json={**body, "host": "bad host;"}).status_code == 400
    r = client.post("/api/v1/admin/email/test")  # port 1 refuses: the real SMTP error is reported
    assert r.status_code == 502 and "Sending failed" in r.json()["detail"]
    # omitting the password keeps it
    client.put("/api/v1/admin/email/smtp", json={k: v for k, v in body.items() if k != "password"})
    assert email.smtp_config(db)["password"] == "s3cret-pw"


def test_privacy_request_notifies_admins_without_personal_data(client, db, outbox):
    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    bad = client.put("/api/v1/admin/settings/notifications", json={"recipients": "not-an-email"})
    assert bad.status_code == 400
    assert client.put("/api/v1/admin/settings/notifications", json={"enabled": True, "recipients": "ops@example.com, sec@example.com"}).status_code == 200
    outbox.clear()
    client.post("/api/v1/privacy-requests", json={"kind": "erasure", "email": "subject@example.org", "details": "please delete"})
    sent = [m for m in outbox if "privacy request" in m[1].lower()]
    assert {m[0] for m in sent} == {"ops@example.com", "sec@example.com"}
    assert all("subject@example.org" not in m[2] and "please delete" not in m[2] for m in sent)


def test_periodic_failed_login_alert_with_cooldown(client, db, outbox):
    from app.services import notify

    settings_store.put(db, "notifications", {"enabled": True, "recipients": "ops@example.com", "failed_logins_per_hour": 3,
                                             "job_failures_per_hour": 0, "disk_free_below_mb": 0, "queue_length_above": 0})
    for _ in range(3):
        db.add(AuditLog(action="auth.login_failed", details={}))
    db.commit()
    assert notify.periodic_check(db, 0, 99999) == ["failed_logins"]
    assert notify.periodic_check(db, 0, 99999) == []  # cooldown
    assert "failed sign-ins" in outbox[-1][1]


def test_notifications_off_by_default(db, outbox):
    from app.services import notify

    assert notify.notify(db, "security", "t", "b") == 0 and outbox == []


# ------------------------------------------------------------------ system
def test_log_buffer_redacts_and_is_viewable(client, db):
    assert logbuffer.redact("user a.b@example.com GET /x?t=SECRETTOKEN&y=1 from 203.0.113.9") == \
        "user [email] GET /x?t=[redacted]&y=1 from [ip]"
    assert "[token]" in logbuffer.redact("session " + "A" * 43)
    job_id = "6f1c2a7e-1b2c-4d5e-8f90-123456789abc"
    assert job_id in logbuffer.redact(f"job {job_id} done")
    logging.getLogger("kc.test").warning("payment for someone@example.com failed")
    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    lines = client.get("/api/v1/admin/system/logs?level=WARNING&q=payment").json()["lines"]
    assert lines and lines[0]["msg"] == "payment for [email] failed"


def test_uvicorn_access_log_query_strings_removed():
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                            ("1.2.3.4:5", "GET", "/api/v1/jobs/x/files/y?t=SECRET", "1.1", 200), None)
    logbuffer.RedactQueryFilter().filter(rec)
    assert "SECRET" not in rec.getMessage() and "/files/y" in rec.getMessage()


def test_system_endpoints(client, db):
    from app.services.ratelimit import get_redis

    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    w = client.get("/api/v1/admin/system/worker").json()
    assert "queue_length" in w and "durations_24h" in w
    get_redis().set("rl:test:abc", 1)
    c = client.get("/api/v1/admin/system/cache").json()
    assert c["redis_ok"] and c["groups"]["rate_limits"]["keys"] >= 1
    assert client.post("/api/v1/admin/system/cache/clear", json={"target": "rate_limits"}).json()["removed"] >= 1
    assert client.post("/api/v1/admin/system/cache/clear", json={"target": "celery"}).status_code == 422
    assert client.post("/api/v1/admin/system/cache/clear", json={"target": "settings"}).status_code == 200
    assert client.post("/api/v1/admin/system/quota/reset", json={"scope": "all"}).status_code == 200
    assert client.get("/api/v1/admin/system/db").json()["size_mb"] >= 0


def test_auditor_can_view_but_not_manage_system(client, db):
    make_user(db, "aud@example.com", role="auditor")
    admin_login(client, "aud@example.com")
    assert client.get("/api/v1/admin/system/cache").status_code == 200
    assert client.post("/api/v1/admin/system/cache/clear", json={"target": "logs"}).status_code == 403


# ------------------------------------------------------------------ SEO and branding
def test_seo_overrides_and_theme(client, db):
    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    assert client.put("/api/v1/admin/seo", json={"path": "/api/v1/x", "title": "abc", "description": "0123456789"}).status_code == 400
    assert client.put("/api/v1/admin/seo", json={"path": "/pdf/merge-pdf", "title": "<b>x</b>", "description": "0123456789"}).status_code == 400
    assert client.put("/api/v1/admin/seo", json={"path": "/pdf/merge-pdf/", "title": "Merge PDFs free", "description": "Combine PDFs quickly and privately.", "noindex": False}).status_code == 200
    site = client.get("/api/v1/site").json()
    assert site["seo"]["/pdf/merge-pdf"]["title"] == "Merge PDFs free"
    assert client.put("/api/v1/admin/settings/branding", json={"theme": "matrix"}).status_code == 400
    assert client.put("/api/v1/admin/settings/branding", json={"theme": "ocean"}).status_code == 200
    assert client.get("/api/v1/site").json()["branding"]["theme"] == "ocean"
    assert client.delete("/api/v1/admin/seo", params={"path": "/pdf/merge-pdf"}).status_code == 204
    assert client.get("/api/v1/site").json()["seo"] == {}


def _head(client, path):
    return client.get("/api/v1/seo/head", params={"path": path})


def test_seo_text_reaches_crawlers_without_a_rebuild(client, db):
    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    for path in ("/", "/pdf", "/pdf/merge-pdf", "/image/image-to-pdf", "/login", "/nope", "/api/v1/x"):
        assert _head(client, path).status_code == 204, path  # unchanged or unknown: nginx keeps the built-in text
    r = client.put("/api/v1/admin/seo", json={"path": "/pdf/merge-pdf", "title": 'Join "A" & B', "description": "Put PDFs together & download.", "noindex": False})
    assert r.status_code == 200
    r = _head(client, "/pdf/merge-pdf")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "<title>Join &quot;A&quot; &amp; B | KnowledgeCrate</title>" in r.text
    assert 'content="Put PDFs together &amp; download."' in r.text and "index,follow" in r.text
    assert 'rel="canonical" href="https://knowledgecrate.in/pdf/merge-pdf"' in r.text
    # an override can hide a page, but never expose one that must stay out of search
    client.put("/api/v1/admin/seo", json={"path": "/pdf/split-pdf", "title": "Split PDF", "description": "Split a PDF here.", "noindex": True})
    client.put("/api/v1/admin/seo", json={"path": "/login", "title": "Log in", "description": "Log in to your account.", "noindex": False})
    assert "noindex" in _head(client, "/pdf/split-pdf").text and "noindex" in _head(client, "/login").text
    # renaming or hiding a tool counts too
    db.get(Tool, "rotate-pdf").name = "Turn PDF pages"
    db.get(Tool, "unlock-pdf").visible = False
    db.commit()
    assert "<title>Turn PDF pages – Free Online, No Sign-up | KnowledgeCrate</title>" in _head(client, "/pdf/rotate-pdf").text
    assert "Page not found" in _head(client, "/pdf/unlock-pdf").text and "noindex" in _head(client, "/pdf/unlock-pdf").text
    client.delete("/api/v1/admin/seo", params={"path": "/pdf/merge-pdf"})
    assert _head(client, "/pdf/merge-pdf").status_code == 204


def test_sitemap_lists_only_indexable_pages(client, db):
    settings_store.put(db, "plans", {"pricing_page_enabled": False})
    db.get(Tool, "unlock-pdf").visible = False
    db.commit()
    xml = client.get("/api/v1/seo/sitemap.xml").text
    assert "<loc>https://knowledgecrate.in/</loc>" in xml and "/pdf/images-to-pdf<" in xml and "/terms<" in xml
    assert "/image/ssc-signature-resize<" in xml and "/pdf/compress-pdf-to-200kb<" in xml  # pages for specific needs
    for gone in ("/pdf/unlock-pdf<", "/image/image-to-pdf<", "/pricing<", "/login<", "/admin<", "/404<"):
        assert gone not in xml, gone
    # <lastmod> only for pages whose text records when it changed (app/content), never a build date
    from app.content import CONTENT_UPDATED
    assert f"<loc>https://knowledgecrate.in/pdf/merge-pdf</loc><lastmod>{CONTENT_UPDATED}</lastmod>" in xml
    assert f"/guides/compress-pdf-to-200kb</loc><lastmod>{CONTENT_UPDATED}</lastmod>" in xml
    assert "<loc>https://knowledgecrate.in/terms</loc></url>" in xml and "<loc>https://knowledgecrate.in/</loc></url>" in xml
    assert "/pdf/compress-pdf-to-200kb</loc></url>" in xml  # preset pages: their text isn't from the pack
    db.get(Tool, "ocr-pdf").visible = False  # its preset page goes with it
    db.commit()
    assert "/pdf/hindi-ocr-pdf<" not in client.get("/api/v1/seo/sitemap.xml").text
    db.get(Tool, "ocr-pdf").visible = True
    db.commit()
    settings_store.put(db, "plans", {"pricing_page_enabled": True})
    db.commit()
    assert "/pricing<" in client.get("/api/v1/seo/sitemap.xml").text


def test_settings_change_reaches_other_processes(db):
    """Another process's cached value is dropped once the epoch changes."""
    settings_store.get(db, "branding")
    settings_store._cache["branding"] = (time.monotonic(), {"site_name": "STALE"})
    settings_store._epoch.update(checked=0.0)
    settings_store.bump_epoch()
    settings_store._cache["branding"] = (time.monotonic(), {"site_name": "STALE"})  # simulate another process
    settings_store._epoch.update(checked=0.0)
    assert settings_store.get(db, "branding")["site_name"] == "KnowledgeCrate"


# ------------------------------------------------------------------ legal details
def test_legal_details_are_checked_and_public(client, db):
    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    url = "/api/v1/admin/settings/privacy"
    for bad in ({"grievance_email": "not an address"}, {"grievance_email": ""}, {"legal_name": 5}, {"legal_name": "x" * 201},
                {"postal_address": "x" * 501}, {"policy_version": " "}):
        assert client.put(url, json=bad).status_code == 400, bad
    assert client.get("/api/v1/site").json()["privacy"]["legal_name"] == ""
    assert client.put(url, json={"legal_name": " Example Tools ", "postal_address": "1 Main Road\nPune 411001",
                                 "grievance_email": "help@example.com"}).status_code == 200
    p = client.get("/api/v1/site").json()["privacy"]
    assert (p["legal_name"], p["postal_address"], p["grievance_email"]) == ("Example Tools", "1 Main Road\nPune 411001", "help@example.com")
