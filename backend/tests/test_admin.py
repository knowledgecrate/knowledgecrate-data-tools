from __future__ import annotations

from sqlalchemy import select

from app.models import AdminRole, AuditLog, User, UserStatus
from app.security import hash_password

PW = "Admin-Password-1"


def make_user(db, email, super_admin=False, role=None):
    from datetime import datetime, timezone
    u = User(email=email, email_normalized=email, password_hash=hash_password(PW), status=UserStatus.ACTIVE,
             email_verified_at=datetime.now(timezone.utc), is_super_admin=super_admin)
    if role:
        u.roles = [db.execute(select(AdminRole).where(AdminRole.name == role)).scalar_one()]
    db.add(u)
    db.commit()
    return u


def login(client, email):
    assert client.post("/api/v1/auth/login", json={"email": email, "password": PW}).status_code == 200


def admin_login(client, email):
    """Password sign-in, then two-factor enrolment (required for every admin action)."""
    from tests.helpers import enroll_mfa

    login(client, email)
    return enroll_mfa(client, PW)


def test_admin_requires_permission(client, db):
    assert client.get("/api/v1/admin/overview").status_code == 401
    make_user(db, "plain@example.com")
    login(client, "plain@example.com")
    assert client.get("/api/v1/admin/overview").status_code == 403


def test_editor_can_manage_catalogue_but_not_users(client, db):
    make_user(db, "ed@example.com", role="editor")
    admin_login(client, "ed@example.com")
    client.get("/api/v1/catalogue")  # registry sync happened at startup
    assert client.patch("/api/v1/admin/tools/merge-pdf", json={"visible": False}).status_code == 200
    assert all(t["slug"] != "merge-pdf" for t in client.get("/api/v1/catalogue").json()["tools"])
    assert client.get("/api/v1/tools/merge-pdf").status_code == 404
    assert client.get("/api/v1/admin/users").status_code == 403
    assert db.execute(select(AuditLog).where(AuditLog.action == "admin.tool_update")).first()


def test_hidden_tool_cannot_be_used(client, db, monkeypatch):
    from sqlalchemy import update
    from app.models import Tool
    from tests.helpers import make_pdf
    client.get("/api/v1/catalogue")
    db.execute(update(Tool).where(Tool.slug == "compress-pdf").values(visible=False))
    db.commit()
    r = client.post("/api/v1/jobs", data={"tool": "compress-pdf", "options": "{}"}, files=[("files", ("a.pdf", make_pdf(1), "application/pdf"))])
    assert r.status_code == 404


def test_custom_script_super_admin_only(client, db):
    make_user(db, "adm@example.com", role="admin")
    admin_login(client, "adm@example.com")
    assert client.put("/api/v1/admin/settings/analytics", json={"ga4_enabled": True, "ga4_measurement_id": "G-ABC1234567"}).status_code == 200
    assert client.put("/api/v1/admin/settings/analytics", json={"ga4_measurement_id": "<script>"}).status_code == 400
    assert client.put("/api/v1/admin/settings/analytics", json={"custom_script_enabled": True}).status_code == 403
    site = client.get("/api/v1/site").json()
    assert site["analytics"]["ga4"] == {"enabled": True, "measurement_id": "G-ABC1234567"}
    assert "custom_script_url" not in str(site)


def test_super_admin_custom_script_needs_confirmation(client, db):
    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    body = {"custom_script_url": "https://cdn.example.com/t.js"}
    assert client.put("/api/v1/admin/settings/analytics", json=body).status_code == 428
    assert client.put("/api/v1/admin/settings/analytics", json={"custom_script_url": "javascript:alert(1)"}, headers={"X-Confirm": "custom-tracking-script"}).status_code == 400
    assert client.put("/api/v1/admin/settings/analytics", json=body, headers={"X-Confirm": "custom-tracking-script"}).status_code == 200


def test_overview_real_data(client, db):
    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    o = client.get("/api/v1/admin/overview").json()
    assert o["users_total"] == 1 and "free_mb" in o["storage"]


def test_limits_setting_applies(client, db):
    make_user(db, "root@example.com", super_admin=True)
    admin_login(client, "root@example.com")
    assert client.put("/api/v1/admin/settings/limits", json={"user_daily_jobs": 25}).status_code == 200
    assert client.get("/api/v1/quota").json()["limit"] == 25
    assert client.put("/api/v1/admin/settings/limits", json={"max_upload_mb": 5000}).status_code == 400
