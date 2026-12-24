"""Paid plans as prepaid passes, and what each person is entitled to.

Free is not a plan row: anonymous visitors and free accounts get the site-wide limits from
Admin → Settings. A pass (PlanGrant) gives a plan's limits from starts_at to ends_at. There is
no auto-renewal: a new pass for someone who already has one starts when the current one ends.
No online payment yet: users send a PlanRequest, the owner takes payment offline and grants.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Plan, PlanGrant, PlanRequest, User

log = logging.getLogger("kc.plans")

LIMIT_KEYS = ("daily_jobs", "max_upload_mb", "max_files_per_job", "retention_minutes", "ocr_max_pages", "priority",
              "api_daily_jobs")
LIMIT_BOUNDS = {"daily_jobs": (1, 100000), "max_upload_mb": (1, 200), "max_files_per_job": (1, 20),
                "retention_minutes": (5, 7 * 24 * 60), "ocr_max_pages": (1, 500),
                "api_daily_jobs": (0, 100000)}  # 0 = no API access with this plan (unless Free has some)
PERIOD_DAYS = {"month": 30, "year": 365}
REMIND_DAYS = 7
# The Pro plan as first seeded by migration 0005 (tests reset to this; admins can change it).
PRO_DEFAULT = {"name": "Pro", "description": "For people who process files every day.", "price_month_paise": 9900,
               "price_year_paise": 99900, "active": True,
               "limits": {"daily_jobs": 200, "max_upload_mb": 200, "max_files_per_job": 20, "retention_minutes": 1440,
                          "ocr_max_pages": 200, "priority": True, "api_daily_jobs": 500}}


def now() -> datetime:
    return datetime.now(timezone.utc)


def free_limits(db: Session, verified: bool) -> dict:
    from app.services import settings_store

    lim = settings_store.get(db, "limits")
    return {
        "daily_jobs": lim["user_daily_jobs"] if verified else lim["anon_daily_jobs"],
        "max_upload_mb": lim["max_upload_mb"],
        "max_files_per_job": lim["max_files_per_job"],
        "retention_minutes": lim["retention_minutes"],
        "ocr_max_pages": lim.get("ocr_max_pages", 30),
        "priority": False,
        "api_daily_jobs": int(lim.get("api_daily_jobs", 20)) if verified else 0,
    }


def active_grant(db: Session, user_id: uuid.UUID, at: datetime | None = None) -> PlanGrant | None:
    at = at or now()
    return db.execute(
        select(PlanGrant).where(PlanGrant.user_id == user_id, PlanGrant.revoked_at.is_(None),
                                PlanGrant.starts_at <= at, PlanGrant.ends_at > at)
        .order_by(PlanGrant.ends_at.desc()).limit(1)
    ).scalars().first()


def coverage_end(db: Session, user_id: uuid.UUID) -> datetime | None:
    """When the user's last valid pass ends (including passes that start later)."""
    return db.scalar(select(func.max(PlanGrant.ends_at)).where(
        PlanGrant.user_id == user_id, PlanGrant.revoked_at.is_(None), PlanGrant.ends_at > now()))


def entitlements(db: Session, user: User | None) -> dict:
    """Limits for this person right now, plus which plan they come from.

    Only verified accounts can hold a plan. A plan never lowers a limit below the free one,
    so editing Free upwards can't leave paying users worse off."""
    verified = bool(user and user.email_verified_at)
    out = free_limits(db, verified) | {"plan": "free", "plan_name": "Free", "plan_ends_at": None}
    if not verified:
        return out
    g = active_grant(db, user.id)
    if g:
        for k in LIMIT_KEYS:
            v = g.plan.limits.get(k)
            if v is None:
                continue
            out[k] = (bool(v) or out[k]) if k == "priority" else max(int(v), out[k])
        end = coverage_end(db, user.id) or g.ends_at
        out |= {"plan": g.plan.slug, "plan_name": g.plan.name, "plan_ends_at": end.isoformat()}
    return out


def plan_view(p: Plan) -> dict:
    return {"slug": p.slug, "name": p.name, "description": p.description,
            "price_month_paise": p.price_month_paise, "price_year_paise": p.price_year_paise,
            "limits": {k: p.limits.get(k) for k in LIMIT_KEYS}, "features": list(p.features or []),
            "active": p.active, "sort_order": p.sort_order}


def grant_view(g: PlanGrant, email: str | None = None) -> dict:
    t = now()
    state = "revoked" if g.revoked_at else "scheduled" if g.starts_at > t else "active" if g.ends_at > t else "expired"
    d = {"id": str(g.id), "plan": g.plan.slug, "plan_name": g.plan.name, "starts_at": g.starts_at.isoformat(),
         "ends_at": g.ends_at.isoformat(), "period": g.period, "source": g.source, "state": state,
         "amount_paise": g.amount_paise, "reference": g.reference, "created_at": g.created_at.isoformat(),
         "revoked_at": g.revoked_at.isoformat() if g.revoked_at else None, "revoke_reason": g.revoke_reason}
    if email is not None:
        d["email"] = email
    return d


def request_view(r: PlanRequest, email: str | None = None) -> dict:
    d = {"id": str(r.id), "plan": r.plan.slug, "plan_name": r.plan.name, "period": r.period, "message": r.message,
         "bill": {"name": r.bill_name or "", "state": r.bill_state or "", "gstin": r.bill_gstin or "", "address": r.bill_address or ""},
         "status": r.status, "created_at": r.created_at.isoformat(),
         "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None}
    if email is not None:
        d["email"] = email
    return d


def grant(db: Session, user: User, plan: Plan, period: str, *, days: int | None = None, by: uuid.UUID | None = None,
          amount_paise: int | None = None, reference: str | None = None, source: str = "manual") -> PlanGrant:
    """Add a prepaid pass. Starts now, or when the user's current coverage ends (passes stack)."""
    if not user.email_verified_at:
        raise ValueError("The account's email address isn't verified yet.")
    length = days if period == "custom" else PERIOD_DAYS.get(period)
    if not length or not 1 <= length <= 3660:
        raise ValueError("Choose 1 month, 1 year, or between 1 and 3660 days.")
    start = max(now(), coverage_end(db, user.id) or now())
    g = PlanGrant(user_id=user.id, plan_id=plan.id, starts_at=start, ends_at=start + timedelta(days=length),
                  period=period, source=source, amount_paise=amount_paise, reference=reference, granted_by=by)
    db.add(g)
    # a granted plan answers any open request for it
    for r in db.execute(select(PlanRequest).where(PlanRequest.user_id == user.id, PlanRequest.status == "open")).scalars():
        r.status, r.resolved_at, r.resolved_by = "granted", now(), by
    db.flush()
    db.refresh(g)
    return g


def _send(db: Session, user: User, key: str, **vars) -> bool:
    from app.services import email

    subject, body = email.render(db, key, **vars)
    return email.send(user.email, subject, body)


def _date(d: datetime) -> str:
    from zoneinfo import ZoneInfo

    from app.config import get_settings

    return d.astimezone(ZoneInfo(get_settings().timezone)).strftime("%d %b %Y")


def send_activated(db: Session, user: User, g: PlanGrant) -> bool:
    """Confirmation email; the invoice for the pass, if there is one, goes with it as a PDF."""
    from app.models import Invoice
    from app.services import email, invoices

    subject, body = email.render(db, "plan_activated", plan=g.plan.name, starts_on=_date(g.starts_at), ends_on=_date(g.ends_at))
    inv = db.execute(select(Invoice).where(Invoice.grant_id == g.id)).scalar_one_or_none()
    if not inv:
        return email.send(user.email, subject, body)
    word = "invoice" if inv.kind == "tax_invoice" else "receipt"
    body += f"\n\nYour {word} {inv.number} is attached. You can download it again from your account page."
    return email.send(user.email, subject, body, [(invoices.file_name(inv), invoices.pdf(inv), "application/pdf")])


def periodic(db: Session) -> list[str]:
    """Reminder 7 days before coverage ends, and a notice when it has ended. Run by the API
    (the worker has no internet access). Each email is sent once per pass; a pass that is
    followed by another one (renewed) gets neither."""
    t = now()
    sent: list[str] = []
    due = db.execute(select(PlanGrant).where(
        PlanGrant.revoked_at.is_(None), PlanGrant.user_id.is_not(None),
        PlanGrant.ends_at <= t + timedelta(days=REMIND_DAYS),
        (PlanGrant.reminded_at.is_(None)) | (PlanGrant.expired_notified_at.is_(None)),
    )).scalars().all()
    for g in due:
        user = db.get(User, g.user_id)
        if not user or user.deleted_at:
            continue
        later = db.scalar(select(func.count()).select_from(PlanGrant).where(
            PlanGrant.user_id == g.user_id, PlanGrant.revoked_at.is_(None), PlanGrant.ends_at > g.ends_at))
        if later:  # renewed: nothing to remind about
            g.reminded_at = g.reminded_at or t
            g.expired_notified_at = g.expired_notified_at or t
            continue
        if g.ends_at <= t:
            if not g.expired_notified_at:
                if g.reminded_at is None:
                    g.reminded_at = t  # too late for a reminder; the expiry notice says it all
                if _send(db, user, "plan_expired", plan=g.plan.name, ends_on=_date(g.ends_at)):
                    g.expired_notified_at = t
                    sent.append(f"expired:{g.id}")
        elif not g.reminded_at and g.ends_at - g.starts_at > timedelta(days=REMIND_DAYS):
            if _send(db, user, "plan_expiring", plan=g.plan.name, ends_on=_date(g.ends_at)):
                g.reminded_at = t
                sent.append(f"reminder:{g.id}")
        elif not g.reminded_at:
            g.reminded_at = t  # pass shorter than the reminder window: skip the reminder
    db.commit()
    return sent
