"""Paid plans: public plan list, the signed-in user's plan and requests, and plan administration.

No online payment yet (decision 32): a verified user requests a plan, the owner takes payment
offline and grants a prepaid pass here. Admin notifications never include the user's email.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import audit, norm
from app.db import get_db
from app.deps import Identity, admin_ip_guard, require_permission, require_user, require_verified
from app.models import Plan, PlanGrant, PlanRequest, User
from app.services import gst, plans, quota, settings_store
from app.services.ratelimit import rate_limit

router = APIRouter(prefix="/api/v1", tags=["plans"])
admin_router = APIRouter(prefix="/api/v1/admin/plans", tags=["admin"], dependencies=[Depends(admin_ip_guard)])

PERIOD_LABEL = {"month": "1 month", "year": "1 year"}


def _pricing_on(db: Session) -> dict:
    cfg = settings_store.get(db, "plans")
    if not cfg.get("pricing_page_enabled"):
        raise HTTPException(404, "Not found.")
    return cfg


def _offered(db: Session) -> list[Plan]:
    return list(db.execute(select(Plan).where(Plan.active).order_by(Plan.sort_order, Plan.id)).scalars())


@router.get("/plans")
def public_plans(db: Session = Depends(get_db)):
    cfg = _pricing_on(db)
    lim = settings_store.get(db, "limits")
    return {
        "free": plans.free_limits(db, verified=True) | {"anon_daily_jobs": lim["anon_daily_jobs"]},
        "plans": [plans.plan_view(p) for p in _offered(db)],
        "instructions": cfg.get("request_instructions") or "",
        "online_payment": False,
        "tax": gst.public_view(settings_store.get(db, "tax")),
    }


@router.get("/me/plan")
def my_plan(ident: Identity = Depends(require_user), db: Session = Depends(get_db)):
    u = ident.user
    ent = plans.entitlements(db, u)
    left = quota.remaining(db, u.id if u.email_verified_at else None, ident.anon_id, ident.ip_hash, ent["daily_jobs"])
    grants = db.execute(select(PlanGrant).where(PlanGrant.user_id == u.id).order_by(PlanGrant.starts_at.desc()).limit(20)).scalars()
    reqs = db.execute(select(PlanRequest).where(PlanRequest.user_id == u.id).order_by(PlanRequest.created_at.desc()).limit(10)).scalars()
    return {
        "entitlements": ent,
        "remaining_today": left,
        "grants": [plans.grant_view(g) for g in grants],
        "requests": [plans.request_view(r) for r in reqs],
        "pricing_page_enabled": bool(settings_store.get(db, "plans").get("pricing_page_enabled")),
    }


class RequestIn(BaseModel):
    plan: str = Field(max_length=40)
    period: str = Field(pattern=r"^(month|year)$")
    message: str | None = Field(None, max_length=500)


@router.post("/plans/requests", status_code=201, dependencies=[Depends(rate_limit("plan-request", 5, 86400, fail_open=False))])
def request_plan(body: RequestIn, request: Request, bg: BackgroundTasks, ident: Identity = Depends(require_verified),
                 db: Session = Depends(get_db)):
    _pricing_on(db)
    p = db.execute(select(Plan).where(Plan.slug == body.plan, Plan.active)).scalar_one_or_none()
    if not p:
        raise HTTPException(404, "Unknown plan.")
    if (p.price_month_paise if body.period == "month" else p.price_year_paise) is None:
        raise HTTPException(400, "This plan isn't offered for that period.")
    if db.execute(select(PlanRequest.id).where(PlanRequest.user_id == ident.user.id, PlanRequest.status == "open")).first():
        raise HTTPException(409, "You already have an open request. We'll be in touch by email.")
    r = PlanRequest(user_id=ident.user.id, plan_id=p.id, period=body.period, message=(body.message or "").strip() or None)
    db.add(r)
    audit(db, "plan.request", request, ident.user_id, plan=p.slug, period=body.period)
    db.commit()
    db.refresh(r)
    from app.services import email
    from app.services.notify import notify_in_new_session

    subject, text = email.render(db, "plan_request_received", plan=p.name, period=PERIOD_LABEL[body.period])
    bg.add_task(email.send, ident.user.email, subject, text)
    bg.add_task(notify_in_new_session, "plan_request", f"New {p.name} plan request",
                f"Someone requested the {p.name} plan ({PERIOD_LABEL[body.period]}). Open Admin → Plans to reply and grant it.")
    return plans.request_view(r)


@router.post("/plans/requests/{rid}/cancel")
def cancel_request(rid: uuid.UUID, request: Request, ident: Identity = Depends(require_user), db: Session = Depends(get_db)):
    r = db.get(PlanRequest, rid)
    if not r or r.user_id != ident.user.id:
        raise HTTPException(404, "Request not found.")
    if r.status != "open":
        raise HTTPException(409, "This request is no longer open.")
    r.status, r.resolved_at = "cancelled", plans.now()
    audit(db, "plan.request_cancel", request, ident.user_id, request_id=str(rid))
    db.commit()
    return plans.request_view(r)


# ------------------------------------------------------------------ admin
MANAGE = Depends(require_permission("plans.manage"))


@admin_router.get("")
def admin_list_plans(ident: Identity = MANAGE, db: Session = Depends(get_db)):
    return [plans.plan_view(p) for p in db.execute(select(Plan).order_by(Plan.sort_order, Plan.id)).scalars()]


class PlanIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=300)
    price_month_paise: int | None = Field(None, ge=100, le=10_000_000)
    price_year_paise: int | None = Field(None, ge=100, le=100_000_000)
    limits: dict
    features: list[str] = Field(default_factory=list, max_length=12)
    active: bool = True


@admin_router.put("/{slug}")
def admin_update_plan(slug: str, body: PlanIn, request: Request, ident: Identity = MANAGE, db: Session = Depends(get_db)):
    p = db.execute(select(Plan).where(Plan.slug == slug)).scalar_one_or_none()
    if not p:
        raise HTTPException(404, "Unknown plan.")
    lim = {}
    for k in plans.LIMIT_KEYS:
        v = body.limits.get(k)
        if k == "priority":
            lim[k] = bool(v)
            continue
        lo, hi = plans.LIMIT_BOUNDS[k]
        if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
            raise HTTPException(400, f"{k} must be a whole number from {lo} to {hi}.")
        lim[k] = v
    feats = [f.strip()[:120] for f in body.features if f.strip()]
    p.name, p.description, p.limits, p.features, p.active = body.name.strip(), body.description.strip(), lim, feats, body.active
    p.price_month_paise, p.price_year_paise = body.price_month_paise, body.price_year_paise
    audit(db, "admin.plan_update", request, ident.user_id, plan=slug, active=body.active,
          price_month_paise=body.price_month_paise, price_year_paise=body.price_year_paise)
    db.commit()
    return plans.plan_view(p)


def _emails(db: Session, ids: set) -> dict:
    ids = {i for i in ids if i}
    return dict(db.execute(select(User.id, User.email).where(User.id.in_(ids))).all()) if ids else {}


@admin_router.get("/requests")
def admin_requests(status: str = Query("open", pattern=r"^(open|all)$"), ident: Identity = MANAGE, db: Session = Depends(get_db)):
    q = select(PlanRequest).order_by(PlanRequest.created_at.desc()).limit(300)
    if status == "open":
        q = q.where(PlanRequest.status == "open")
    rows = list(db.execute(q).scalars())
    em = _emails(db, {r.user_id for r in rows})
    return [plans.request_view(r, em.get(r.user_id, "(deleted account)")) for r in rows]


@admin_router.post("/requests/{rid}/decline")
def admin_decline(rid: uuid.UUID, request: Request, ident: Identity = MANAGE, db: Session = Depends(get_db)):
    r = db.get(PlanRequest, rid)
    if not r:
        raise HTTPException(404)
    if r.status != "open":
        raise HTTPException(409, "This request is no longer open.")
    r.status, r.resolved_at, r.resolved_by = "declined", plans.now(), ident.user_id
    audit(db, "admin.plan_request_decline", request, ident.user_id, request_id=str(rid))
    db.commit()
    return {"ok": True}


@admin_router.get("/grants")
def admin_grants(q: str | None = Query(None, max_length=320), ident: Identity = MANAGE, db: Session = Depends(get_db)):
    stmt = select(PlanGrant).order_by(PlanGrant.created_at.desc()).limit(300)
    if q:
        stmt = stmt.join(User, User.id == PlanGrant.user_id).where(User.email_normalized.contains(norm(q)))
    rows = list(db.execute(stmt).scalars())
    em = _emails(db, {g.user_id for g in rows})
    return [plans.grant_view(g, em.get(g.user_id, "(deleted account)")) for g in rows]


class GrantIn(BaseModel):
    email: str = Field(max_length=320)
    plan: str = Field(max_length=40)
    period: str = Field(pattern=r"^(month|year|custom)$")
    days: int | None = Field(None, ge=1, le=3660)
    amount_paise: int | None = Field(None, ge=0, le=100_000_000)
    reference: str | None = Field(None, max_length=200)
    notify_user: bool = True


@admin_router.post("/grants", status_code=201)
def admin_grant(body: GrantIn, request: Request, bg: BackgroundTasks, ident: Identity = MANAGE, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.email_normalized == norm(body.email), User.deleted_at.is_(None))).scalar_one_or_none()
    if not user:
        raise HTTPException(404, "No account with that email address.")
    p = db.execute(select(Plan).where(Plan.slug == body.plan)).scalar_one_or_none()
    if not p:
        raise HTTPException(404, "Unknown plan.")
    try:
        g = plans.grant(db, user, p, body.period, days=body.days, by=ident.user_id, amount_paise=body.amount_paise,
                        reference=(body.reference or "").strip() or None)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    audit(db, "admin.plan_grant", request, ident.user_id, target=str(user.id), plan=p.slug, period=body.period,
          days=(g.ends_at - g.starts_at).days, grant_id=str(g.id))
    db.commit()
    if body.notify_user:
        bg.add_task(_send_activated, g.id)
    return plans.grant_view(g, user.email)


def _send_activated(grant_id: uuid.UUID) -> None:
    from app.db import get_sessionmaker

    with get_sessionmaker()() as db:
        g = db.get(PlanGrant, grant_id)
        user = db.get(User, g.user_id) if g and g.user_id else None
        if user:
            plans.send_activated(db, user, g)


class RevokeIn(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


@admin_router.post("/grants/{gid}/revoke")
def admin_revoke(gid: uuid.UUID, body: RevokeIn, request: Request, ident: Identity = MANAGE, db: Session = Depends(get_db)):
    g = db.get(PlanGrant, gid)
    if not g:
        raise HTTPException(404)
    if g.revoked_at:
        raise HTTPException(409, "Already revoked.")
    g.revoked_at, g.revoked_by, g.revoke_reason = plans.now(), ident.user_id, body.reason.strip()
    audit(db, "admin.plan_revoke", request, ident.user_id, grant_id=str(gid), target=str(g.user_id) if g.user_id else None)
    db.commit()
    return plans.grant_view(g)
