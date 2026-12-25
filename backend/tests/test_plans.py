"""Paid plans: entitlements, prepaid passes (stacking, revoke, expiry emails), requests, admin, priority."""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import select, update

from app.models import Job, Plan, PlanGrant, PlanRequest, User
from app.services import plans, settings_store
from tests.helpers import make_pdf, run_job_inline
from tests.test_admin import admin_login, login, make_user


def pro(db) -> Plan:
    return db.execute(select(Plan).where(Plan.slug == "pro")).scalar_one()


def pricing_on(db, on=True):
    settings_store.put(db, "plans", {"pricing_page_enabled": on})
    db.commit()


def test_free_by_default_and_pass_raises_limits(db):
    u = make_user(db, "a@example.com")
    ent = plans.entitlements(db, u)
    lim = settings_store.get(db, "limits")
    assert ent["plan"] == "free" and ent["daily_jobs"] == lim["user_daily_jobs"] and ent["priority"] is False
    assert plans.entitlements(db, None)["daily_jobs"] == lim["anon_daily_jobs"]
    g = plans.grant(db, u, pro(db), "month")
    db.commit()
    ent = plans.entitlements(db, u)
    assert ent["plan"] == "pro" and ent["daily_jobs"] == 200 and ent["max_upload_mb"] == 200
    assert ent["retention_minutes"] == 1440 and ent["ocr_max_pages"] == 200 and ent["priority"] is True
    assert (g.ends_at - g.starts_at).days == 30
    # a plan never lowers a limit below Free
    settings_store.put(db, "limits", {"user_daily_jobs": 500})
    db.commit()
    assert plans.entitlements(db, u)["daily_jobs"] == 500


def test_unverified_accounts_cannot_hold_a_plan(db):
    u = make_user(db, "b@example.com")
    u.email_verified_at = None
    db.commit()
    try:
        plans.grant(db, u, pro(db), "month")
        raise AssertionError("granted to unverified account")
    except ValueError as e:
        assert "verified" in str(e)


def test_passes_stack_and_revoke(db):
    u = make_user(db, "c@example.com")
    g1 = plans.grant(db, u, pro(db), "month")
    g2 = plans.grant(db, u, pro(db), "year")  # renewal bought early: starts when the first ends
    db.commit()
    assert g2.starts_at == g1.ends_at and (g2.ends_at - g2.starts_at).days == 365
    assert plans.entitlements(db, u)["plan_ends_at"] == g2.ends_at.isoformat()
    g1.revoked_at = plans.now()
    db.commit()
    assert plans.entitlements(db, u)["plan"] == "free"  # the later pass hasn't started yet


def _age(db, g: PlanGrant, ends_in: timedelta, length: timedelta = timedelta(days=30)):
    g.ends_at = plans.now() + ends_in
    g.starts_at = g.ends_at - length
    db.commit()


def test_reminder_then_expiry_emails_sent_once(db, outbox):
    u = make_user(db, "d@example.com")
    g = plans.grant(db, u, pro(db), "month")
    db.commit()
    assert plans.periodic(db) == []
    _age(db, g, timedelta(days=5))
    assert plans.periodic(db) == [f"reminder:{g.id}"]
    assert "ends on" in outbox[-1][1] and outbox[-1][0] == "d@example.com"
    assert plans.periodic(db) == []
    _age(db, g, timedelta(minutes=-1))
    assert plans.periodic(db) == [f"expired:{g.id}"] and "has ended" in outbox[-1][1]
    assert plans.periodic(db) == [] and plans.entitlements(db, u)["plan"] == "free"
    assert not any("$" in s + b for _, s, b, *_ in outbox)


def test_no_reminders_when_renewed(db, outbox):
    u = make_user(db, "e@example.com")
    g = plans.grant(db, u, pro(db), "month")
    plans.grant(db, u, pro(db), "month")
    db.commit()
    _age(db, g, timedelta(days=2))
    assert plans.periodic(db) == [] and outbox == []


def test_request_flow_and_admin_grant(client, db, outbox):
    make_user(db, "root@example.com", super_admin=True)
    settings_store.put(db, "notifications", {"enabled": True, "recipients": "ops@example.com"})
    db.commit()
    make_user(db, "buyer@example.com")
    login(client, "buyer@example.com")
    assert client.get("/api/v1/plans").status_code == 404  # pricing page off by default
    assert client.post("/api/v1/plans/requests", json={"plan": "pro", "period": "month"}).status_code == 404
    pricing_on(db)
    pub = client.get("/api/v1/plans").json()
    assert pub["online_payment"] is False and pub["plans"][0]["price_month_paise"] == 9900
    r = client.post("/api/v1/plans/requests", json={"plan": "pro", "period": "year", "message": "UPI please"})
    assert r.status_code == 201, r.text
    assert client.post("/api/v1/plans/requests", json={"plan": "pro", "period": "month"}).status_code == 409
    to = {m[0]: (m[1], m[2]) for m in outbox}
    assert "We received your Pro plan request" in to["buyer@example.com"][0]
    assert "New Pro plan request" in to["ops@example.com"][0]
    assert "buyer@example.com" not in to["ops@example.com"][1]  # no user emails in admin notifications
    me = client.get("/api/v1/me/plan").json()
    assert me["entitlements"]["plan"] == "free" and me["requests"][0]["status"] == "open"

    client.cookies.clear()
    admin_login(client, "root@example.com")
    reqs = client.get("/api/v1/admin/plans/requests").json()
    assert reqs[0]["email"] == "buyer@example.com" and reqs[0]["message"] == "UPI please"
    g = client.post("/api/v1/admin/plans/grants", json={"email": "buyer@example.com", "plan": "pro", "period": "year",
                                                         "amount_paise": 99900, "reference": "UPI 123"})
    assert g.status_code == 201, g.text
    assert "is confirmed" in outbox[-1][1] and outbox[-1][0] == "buyer@example.com"
    assert client.get("/api/v1/admin/plans/requests").json() == []  # answered by the grant
    assert client.get("/api/v1/admin/plans/grants?q=buyer").json()[0]["amount_paise"] == 99900
    assert client.post("/api/v1/admin/plans/grants", json={"email": "nobody@example.com", "plan": "pro", "period": "month"}).status_code == 404
    rv = client.post(f"/api/v1/admin/plans/grants/{g.json()['id']}/revoke", json={"reason": "refunded"})
    assert rv.status_code == 200 and rv.json()["state"] == "revoked"
    buyer = db.execute(select(User).where(User.email == "buyer@example.com")).scalar_one()
    db.expire_all()
    assert plans.entitlements(db, buyer)["plan"] == "free"


def test_user_can_cancel_own_request_only(client, db):
    pricing_on(db)
    make_user(db, "x@example.com")
    make_user(db, "y@example.com")
    login(client, "x@example.com")
    rid = client.post("/api/v1/plans/requests", json={"plan": "pro", "period": "month"}).json()["id"]
    client.cookies.clear()
    login(client, "y@example.com")
    assert client.post(f"/api/v1/plans/requests/{rid}/cancel").status_code == 404
    client.cookies.clear()
    login(client, "x@example.com")
    assert client.post(f"/api/v1/plans/requests/{rid}/cancel").json()["status"] == "cancelled"


def test_plans_admin_requires_permission_and_validates(client, db):
    make_user(db, "ed@example.com", role="editor")
    admin_login(client, "ed@example.com")
    assert client.get("/api/v1/admin/plans").status_code == 403
    assert client.put("/api/v1/admin/settings/plans", json={"pricing_page_enabled": True}).status_code == 403
    client.cookies.clear()
    make_user(db, "boss@example.com", role="admin")
    admin_login(client, "boss@example.com")
    body = client.get("/api/v1/admin/plans").json()[0]
    body["limits"]["max_upload_mb"] = 500
    assert client.put("/api/v1/admin/plans/pro", json=body).status_code == 400  # over the server's 200 MB
    body["limits"]["max_upload_mb"] = 150
    body["price_month_paise"] = 14900
    assert client.put("/api/v1/admin/plans/pro", json=body).json()["price_month_paise"] == 14900
    assert client.put("/api/v1/admin/settings/plans", json={"pricing_page_enabled": "yes"}).status_code == 400
    assert client.put("/api/v1/admin/settings/plans", json={"pricing_page_enabled": True}).status_code == 200


def test_pro_jobs_get_plan_limits_and_priority_queue(client, db, monkeypatch):
    sent = []
    monkeypatch.setattr("app.worker.dispatch.enqueue", lambda jid, prio=False, long=False: sent.append(prio))
    u = make_user(db, "p@example.com")
    login(client, "p@example.com")

    def submit(tool="ocr-pdf", pages=1):
        return client.post("/api/v1/jobs", data={"tool": tool, "options": json.dumps({})},
                           files=[("files", ("a.pdf", make_pdf(pages), "application/pdf"))])

    r = submit()
    assert r.status_code == 201 and "_ocr_max_pages" not in r.json()["job"]["options"]
    free_job = db.get(Job, r.json()["job"]["id"])
    assert free_job.options["_ocr_max_pages"] == 30 and free_job.priority is False and sent[-1] is False
    plans.grant(db, u, pro(db), "month")
    db.commit()
    q = client.get("/api/v1/quota").json()
    assert q["plan"] == "pro" and q["limit"] == 200 and q["max_upload_mb"] == 200
    r = submit(pages=35)
    job = db.get(Job, r.json()["job"]["id"])
    assert job.priority is True and sent[-1] is True and job.options["_ocr_max_pages"] == 200
    assert job.expires_at - job.created_at > timedelta(hours=23)
    run_job_inline(str(job.id))  # 35 pages: over Free's 30, within Pro's 200
    db.expire_all()
    assert db.get(Job, job.id).state.value == "COMPLETED"


def test_export_includes_plan_data_and_passes_survive_deletion(client, db):
    from tests.test_admin import PW

    u = make_user(db, "del@example.com")
    plans.grant(db, u, pro(db), "month", amount_paise=9900)
    db.add(PlanRequest(user_id=u.id, plan_id=pro(db).id, period="year"))
    db.commit()
    login(client, "del@example.com")
    exp = client.get("/api/v1/auth/export").json()
    assert exp["plan_passes"][0]["plan"] == "pro" and exp["plan_requests"][0]["period"] == "year"
    assert client.post("/api/v1/auth/delete-account", json={"password": PW}).status_code == 200
    db.expire_all()
    left = db.execute(select(PlanGrant)).scalars().all()
    assert len(left) == 1 and left[0].user_id is None and left[0].amount_paise == 9900  # payment record kept, anonymised
    assert db.execute(select(PlanRequest)).scalars().all() == []
    db.execute(update(PlanGrant).values(revoked_at=plans.now()))
    db.commit()


def test_gst_details_checks_and_pricing(client, db):
    from app.services import gst

    assert gst.gstin_problem("29ABCDE1234F1ZW") is None
    assert "check digit" in gst.gstin_problem("29ABCDE1234F1ZX")
    assert "state code" in gst.gstin_problem("99ABCDE1234F1ZW")
    assert "PAN" in gst.gstin_problem("29ABCD01234F1ZW")
    assert gst.split(9900, 18, False) == {"base": 9900, "gst": 1782, "total": 11682}
    assert gst.split(99900, 18, False)["total"] == 117882
    assert gst.split(9900, 18, True) == {"base": 8390, "gst": 1510, "total": 9900}

    make_user(db, "ed@example.com", role="editor")
    admin_login(client, "ed@example.com")
    assert client.put("/api/v1/admin/settings/tax", json={"gst_registered": False}).status_code == 403
    client.cookies.clear()
    make_user(db, "boss@example.com", role="admin")
    admin_login(client, "boss@example.com")
    put = lambda body: client.put("/api/v1/admin/settings/tax", json=body)  # noqa: E731
    assert put({"gst_registered": True}).status_code == 400  # no GSTIN yet
    assert put({"gst_registered": True, "gstin": "29ABCDE1234F1ZX", "state_code": "29"}).status_code == 400
    r = put({"gst_registered": True, "gstin": "29abcde1234f1zw", "state_code": "27"})
    assert r.status_code == 400 and "Karnataka" in r.json()["detail"]
    assert put({"sac_code": "123456"}).status_code == 400
    assert put({"gst_rate_percent": 0}).status_code == 400
    assert put({"surprise": 1}).status_code == 400
    ok = put({"gst_registered": True, "gstin": " 29abcde1234f1zw ", "state_code": "29", "sac_code": "998314"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["gstin"] == "29ABCDE1234F1ZW" and ok.json()["prices_include_gst"] is False
    assert put({"state_code": "27"}).status_code == 400  # still has to match the stored GSTIN

    pricing_on(db)
    client.cookies.clear()
    pub = client.get("/api/v1/plans").json()
    assert pub["tax"] == {"gst": True, "rate": 18, "inclusive": False}
    assert "29ABCDE1234F1ZW" not in json.dumps(pub) and "998314" not in json.dumps(pub)


def test_site_says_how_long_pro_keeps_results(client, db):
    """The footer and Privacy Policy read Pro's retention from /site, and an admin change shows up there."""
    pro = db.execute(select(Plan).where(Plan.slug == "pro")).scalar_one()
    old = dict(pro.limits)
    assert client.get("/api/v1/site").json()["limits"]["pro_retention_minutes"] == old["retention_minutes"]
    pro.limits = {**old, "retention_minutes": 2880}
    db.commit()
    assert client.get("/api/v1/site").json()["limits"]["pro_retention_minutes"] == 2880
    pro.limits = old
    db.commit()
