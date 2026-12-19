"""Jobs API with personal API keys: creation, Bearer auth without CSRF, scope, separate quota, revoke."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from starlette.testclient import TestClient

from app.models import ApiKey, Job, QuotaUsage, UserStatus
from app.services import plans, settings_store
from tests.helpers import make_pdf, run_job_inline
from tests.test_admin import PW, admin_login, login, make_user


@pytest.fixture
def raw():
    """A client like a script: no cookies, no CSRF header."""
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def no_queue(monkeypatch):
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, *a: None)


def new_key(client, name="server") -> str:
    r = client.post("/api/v1/account/api-keys", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["key"]


def pdf_job(c, key, tool="merge-pdf"):
    files = [("files", ("a.pdf", make_pdf(1), "application/pdf")), ("files", ("b.pdf", make_pdf(2), "application/pdf"))]
    return c.post("/api/v1/jobs", headers={"Authorization": f"Bearer {key}"}, data={"tool": tool, "options": "{}"}, files=files)


def test_create_use_download_and_separate_quota(client, raw, db, outbox):
    make_user(db, "dev@example.com")
    login(client, "dev@example.com")
    key = new_key(client)
    assert key.startswith("kc_") and len(key) > 40
    assert "API key" in outbox[-1][1] and key not in outbox[-1][2]  # notification, without the key
    stored = db.execute(select(ApiKey)).scalar_one()
    assert stored.token_hash != key and key not in stored.token_hash and stored.prefix == key[:11]
    listing = client.get("/api/v1/account/api-keys").json()
    assert listing["api_limit"] == 20 and listing["keys"][0]["prefix"] == key[:11] and "key" not in listing["keys"][0]

    r = pdf_job(raw, key)  # no cookie, no CSRF token
    assert r.status_code == 201, r.text
    jid = r.json()["job"]["id"]
    job = db.get(Job, uuid.UUID(jid))
    assert job.api_key_id == stored.id
    run_job_inline(jid)
    H = {"Authorization": f"Bearer {key}"}
    j = raw.get(f"/api/v1/jobs/{jid}", headers=H).json()
    assert j["state"] == "COMPLETED"
    d = raw.get(f"/api/v1/jobs/{jid}/files/{j['outputs'][0]['id']}", headers=H)
    assert d.status_code == 200 and d.content.startswith(b"%PDF")
    assert raw.get("/api/v1/me/jobs", headers=H).json()[0]["id"] == jid

    db.expire_all()
    kinds = {q.subject_type for q in db.execute(select(QuotaUsage).where(QuotaUsage.accepted_jobs > 0)).scalars()}
    assert kinds == {"api"}  # website allowance untouched
    q = client.get("/api/v1/quota").json()
    assert q["remaining"] == q["limit"] and q["api_remaining"] == 19
    assert raw.get("/api/v1/quota", headers=H).json()["remaining"] == 19
    assert client.get("/api/v1/account/api-keys").json()["keys"][0]["jobs_today"] == 1

    # someone else's key can't see the job
    make_user(db, "other@example.com")
    from app.main import app
    from tests.conftest import Client

    with Client(app) as other:
        login(other, "other@example.com")
        k2 = new_key(other)
    assert raw.get(f"/api/v1/jobs/{jid}", headers={"Authorization": f"Bearer {k2}"}).status_code == 404


def test_keys_only_work_on_the_jobs_api(client, raw, db):
    make_user(db, "admin@example.com", super_admin=True)
    admin_login(client, "admin@example.com")
    key = new_key(client)
    H = {"Authorization": f"Bearer {key}"}
    assert raw.get("/api/v1/auth/me", headers=H).status_code == 403
    assert raw.get("/api/v1/admin/users", headers=H).status_code == 403
    assert raw.post("/api/v1/account/api-keys", headers=H, json={"name": "x"}).status_code == 403
    assert raw.get("/api/v1/account/api-keys", headers=H).status_code == 403
    assert raw.post("/api/v1/auth/change-password", headers=H, json={"current": PW, "new": "x" * 20}).status_code == 403
    # a bad key is never "rescued" by the browser session cookie
    assert client.get("/api/v1/me/jobs", headers={"Authorization": "Bearer kc_wrong"}).status_code == 401
    assert client.get("/api/v1/me/jobs", headers={"Authorization": "Bearer something"}).status_code == 401
    # without a key, the cookie path still needs CSRF
    assert raw.post("/api/v1/jobs", data={"tool": "merge-pdf"}).status_code == 403


def test_revoke_limits_and_switch(client, raw, db):
    u = make_user(db, "lim@example.com")
    login(client, "lim@example.com")
    key = new_key(client)
    H = {"Authorization": f"Bearer {key}"}
    settings_store.put(db, "limits", {"api_daily_jobs": 1})
    db.commit()
    assert pdf_job(raw, key).status_code == 201
    r = pdf_job(raw, key)
    assert r.status_code == 429 and "API limit of 1" in r.json()["detail"]

    settings_store.put(db, "limits", {"api_daily_jobs": 0})
    db.commit()
    assert pdf_job(raw, key).status_code == 403
    assert client.post("/api/v1/account/api-keys", json={"name": "b"}).status_code == 403
    plans.grant(db, u, plans_pro(db), "month")  # Pro includes API jobs (500 by default)
    db.commit()
    assert plans.entitlements(db, u)["api_daily_jobs"] == 500
    assert pdf_job(raw, key).status_code == 201

    settings_store.put(db, "api", {"enabled": False})
    db.commit()
    assert raw.get("/api/v1/me/jobs", headers=H).status_code == 403
    settings_store.put(db, "api", {"enabled": True})
    db.commit()

    kid = client.get("/api/v1/account/api-keys").json()["keys"][0]["id"]
    assert client.delete(f"/api/v1/account/api-keys/{kid}").json()["revoked_at"]
    assert raw.get("/api/v1/me/jobs", headers=H).status_code == 401


def plans_pro(db):
    from app.models import Plan

    return db.execute(select(Plan).where(Plan.slug == "pro")).scalar_one()


def test_key_rules(client, raw, db):
    u = make_user(db, "rules@example.com")
    login(client, "rules@example.com")
    keys = [new_key(client, f"k{i}") for i in range(5)]
    r = client.post("/api/v1/account/api-keys", json={"name": "six"})
    assert r.status_code == 409
    # suspended accounts' keys stop working; unverified accounts can't make keys
    u = db.merge(u)
    u.status = UserStatus.DISABLED
    db.commit()
    assert raw.get("/api/v1/me/jobs", headers={"Authorization": f"Bearer {keys[0]}"}).status_code == 401
    u.status = UserStatus.PENDING
    db.commit()
    assert client.post("/api/v1/account/api-keys", json={"name": "x"}).status_code in (401, 403)
    # anonymous visitors can't manage keys
    assert raw.get("/api/v1/account/api-keys").status_code == 401


def test_account_deletion_removes_keys(client, raw, db):
    make_user(db, "gone@example.com")
    login(client, "gone@example.com")
    key = new_key(client)
    assert "api_keys" in client.get("/api/v1/auth/export").json()
    assert client.post("/api/v1/auth/delete-account", json={"password": PW}).status_code == 200
    db.expire_all()
    assert db.execute(select(ApiKey)).first() is None
    assert raw.get("/api/v1/me/jobs", headers={"Authorization": f"Bearer {key}"}).status_code == 401
