from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import AuditLog, ConsentRecord, User, UserStatus
from tests.conftest import Client, otp_from

PW = "Correct-Horse-9"


def register(client, outbox, email="asha@example.com"):
    r = client.post("/api/v1/auth/register", json={"email": email, "password": PW, "accept_terms": True, "birth_date": "1990-05-17"})
    assert r.status_code == 202
    return otp_from(outbox)


def test_register_verify_login_logout(client, outbox, db):
    code = register(client, outbox)
    u = db.execute(select(User)).scalar_one()
    assert u.status == UserStatus.PENDING and u.password_hash.startswith("$argon2id$")
    assert client.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": PW}).status_code == 403
    assert client.post("/api/v1/auth/verify-email", json={"email": "asha@example.com", "code": "000000" if code != "000000" else "111111"}).status_code == 400
    r = client.post("/api/v1/auth/verify-email", json={"email": "asha@example.com", "code": code})
    assert r.status_code == 200 and r.json()["verified"]
    # code is single-use
    assert client.post("/api/v1/auth/verify-email", json={"email": "asha@example.com", "code": code}).status_code == 400
    assert client.get("/api/v1/auth/me").json()["email"] == "asha@example.com"
    client.post("/api/v1/auth/logout")
    assert client.get("/api/v1/auth/me").json() is None
    assert client.post("/api/v1/auth/login", json={"email": "ASHA@example.com", "password": "wrong"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "ASHA@example.com", "password": PW}).status_code == 200


def test_registration_does_not_enumerate(client, outbox):
    register(client, outbox)
    r = client.post("/api/v1/auth/register", json={"email": "asha@example.com", "password": PW, "accept_terms": True, "birth_date": "1990-05-17"})
    assert r.status_code == 202 and r.json() == {"message": "If the address can be used, we have sent an email with next steps."}


def test_weak_password_and_terms(client, outbox):
    assert client.post("/api/v1/auth/register", json={"email": "b@example.com", "password": "short", "accept_terms": True, "birth_date": "1990-05-17"}).status_code == 400
    assert client.post("/api/v1/auth/register", json={"email": "b@example.com", "password": PW, "accept_terms": False, "birth_date": "1990-05-17"}).status_code == 400


def test_otp_attempt_limit(client, outbox):
    code = register(client, outbox)
    wrong = "123456" if code != "123456" else "654321"
    for _ in range(5):
        client.post("/api/v1/auth/verify-email", json={"email": "asha@example.com", "code": wrong})
    # even the right code fails after max attempts
    assert client.post("/api/v1/auth/verify-email", json={"email": "asha@example.com", "code": code}).status_code == 400


def test_magic_link_and_password_reset(client, outbox):
    code = register(client, outbox)
    client.post("/api/v1/auth/verify-email", json={"email": "asha@example.com", "code": code})
    client.post("/api/v1/auth/logout")
    client.post("/api/v1/auth/magic-link", json={"email": "asha@example.com"})
    token = outbox[-1][2].split("#token=")[1].split()[0]
    assert client.post("/api/v1/auth/magic-link/consume", json={"token": token}).status_code == 200
    assert client.post("/api/v1/auth/magic-link/consume", json={"token": token}).status_code == 400  # single use
    client.post("/api/v1/auth/password-reset", json={"email": "asha@example.com"})
    token = outbox[-1][2].split("#token=")[1].split()[0]
    assert client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "password": "New-Password-77"}).status_code == 200
    # reset revokes all sessions
    assert client.get("/api/v1/auth/me").json() is None
    assert client.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "New-Password-77"}).status_code == 200


def test_sessions_revoke_export_delete(client, outbox, db):
    code = register(client, outbox)
    client.post("/api/v1/auth/verify-email", json={"email": "asha@example.com", "code": code})
    from app.main import app
    with Client(app) as other:
        other.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": PW})
        sessions = client.get("/api/v1/auth/sessions").json()
        assert len(sessions) == 2
        victim = next(s for s in sessions if not s["current"])
        assert client.delete(f"/api/v1/auth/sessions/{victim['id']}").status_code == 200
        assert other.get("/api/v1/auth/me").json() is None
    exp = client.get("/api/v1/auth/export").json()
    assert exp["account"]["email"] == "asha@example.com"
    assert client.post("/api/v1/auth/delete-account", json={"password": "wrong"}).status_code == 400
    assert client.post("/api/v1/auth/delete-account", json={"password": PW}).status_code == 200
    assert db.execute(select(User)).first() is None


def test_verified_user_quota_is_higher(client, outbox):
    code = register(client, outbox)
    client.post("/api/v1/auth/verify-email", json={"email": "asha@example.com", "code": code})
    assert client.get("/api/v1/quota").json()["limit"] == 10


def test_consent_record_and_privacy_request(client, db):
    import uuid
    cid = str(uuid.uuid4())
    r = client.post("/api/v1/consent", json={"consent_id": cid, "policy_version": "2026-12-10", "choices": {"analytics": False}, "source": "banner"})
    assert r.status_code == 201
    rec = db.execute(select(ConsentRecord)).scalar_one()
    assert rec.choices == {"necessary": True, "analytics": False, "marketing": False}
    assert client.post("/api/v1/consent", json={"consent_id": cid, "policy_version": "x", "choices": {"spy": True}, "source": "banner"}).status_code == 400
    r = client.post("/api/v1/privacy-requests", json={"kind": "erasure", "email": "x@example.com", "details": "please delete"})
    assert r.status_code == 201


def test_login_rate_limited(client):
    codes = [client.post("/api/v1/auth/login", json={"email": "x@example.com", "password": "bad"}).status_code for _ in range(12)]
    assert codes[-1] == 429


def _birthday(years: int, days: int = 0) -> str:
    """The date of birth of someone who turns `years` in `days` days."""
    d = datetime.now(timezone.utc).date() + timedelta(days=days)
    if (d.month, d.day) == (2, 29):  # no such day 18 years earlier
        d = d.replace(day=28) if days == 0 else d + timedelta(days=1)
    return d.replace(year=d.year - years).isoformat()


@pytest.mark.parametrize("born,status", [
    (_birthday(18), 202), (_birthday(18, 1), 403), (_birthday(10), 403),
    ((datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat(), 400), ("1850-01-01", 400), (None, 422), ("", 422)])
def test_accounts_are_for_adults_only(client, outbox, db, born, status):
    body = {"email": "teen@example.com", "password": PW, "accept_terms": True, "birth_date": born}
    assert client.post("/api/v1/auth/register", json=body).status_code == status
    assert (db.execute(select(User)).first() is not None) == (status == 202)
    assert bool(outbox) == (status == 202)


def test_date_of_birth_is_not_kept(client, outbox, db):
    register(client, outbox)
    assert not any("birth" in c.name for c in User.__table__.columns)
    log = db.execute(select(AuditLog).where(AuditLog.action == "user.register")).scalar_one()
    assert log.details == {"age_checked": True}
