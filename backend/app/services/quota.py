"""Daily job quotas (accepted jobs) with reservations.

A reservation is held when a job is accepted for processing. If the job then
fails because of a server-side problem the reservation is released, so users
are not charged for our errors. Validation failures happen *before*
acceptance and never consume quota.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import QuotaReservation, QuotaUsage


class QuotaExceeded(Exception):
    pass


def today() -> date:
    return datetime.now(ZoneInfo(get_settings().timezone)).date()


def _row(db: Session, subject_type: str, key: str) -> QuotaUsage:
    d = today()
    db.execute(
        insert(QuotaUsage)
        .values(subject_type=subject_type, subject_key=key, day=d, accepted_jobs=0)
        .on_conflict_do_nothing(index_elements=["subject_type", "subject_key", "day"])
    )
    return db.execute(
        select(QuotaUsage)
        .where(QuotaUsage.subject_type == subject_type, QuotaUsage.subject_key == key, QuotaUsage.day == d)
        .with_for_update()
    ).scalar_one()


def subjects(user_id: uuid.UUID | None, anon_id: uuid.UUID | None, ip_h: str, api: bool = False) -> list[tuple[str, str]]:
    if api:  # jobs created with an API key have their own daily count, separate from the website
        return [("api", str(user_id))]
    if user_id:
        return [("user", str(user_id))]
    # anonymous users are limited per browser session AND per (hashed) IP,
    # so clearing cookies does not reset the quota
    out = [("ip", ip_h)]
    if anon_id:
        out.append(("anon", str(anon_id)))
    return out


def remaining(db: Session, user_id, anon_id, ip_h: str, limit: int, api: bool = False) -> int:
    d = today()
    used = 0
    for st, key in subjects(user_id, anon_id, ip_h, api):
        row = db.execute(
            select(QuotaUsage).where(QuotaUsage.subject_type == st, QuotaUsage.subject_key == key, QuotaUsage.day == d)
        ).scalar_one_or_none()
        used = max(used, row.accepted_jobs if row else 0)
    return max(0, limit - used)


def reserve(db: Session, job_id: uuid.UUID, user_id, anon_id, ip_h: str, limit: int, api: bool = False,
            units: int = 1) -> None:
    """Count `units` jobs (a workflow run over several files counts one per file) against today's limit."""
    rows = [_row(db, st, key) for st, key in subjects(user_id, anon_id, ip_h, api)]
    if any(r.accepted_jobs >= limit for r in rows):
        raise QuotaExceeded(f"Daily {'API ' if api else ''}limit of {limit} jobs reached. It resets at midnight IST.")
    left = min(limit - r.accepted_jobs for r in rows)
    if units > left:
        raise QuotaExceeded(f"This run counts as {units} jobs (one per file), but you have {left} left today. "
                            "Use fewer files or try again after midnight IST.")
    for r in rows:
        r.accepted_jobs += units
    # the reservation references the primary subject row (user or ip)
    db.add(QuotaReservation(job_id=job_id, quota_usage_id=rows[0].id, status="held", units=units))
    db.flush()


def release(db: Session, job_id: uuid.UUID, user_id, anon_id, ip_h: str | None) -> None:
    res = db.execute(select(QuotaReservation).where(QuotaReservation.job_id == job_id).with_for_update()).scalar_one_or_none()
    if not res or res.status != "held":
        return
    primary = db.get(QuotaUsage, res.quota_usage_id, with_for_update=True)
    targets = [primary] if primary else []
    if anon_id and not user_id:
        a = db.execute(
            select(QuotaUsage).where(QuotaUsage.subject_type == "anon", QuotaUsage.subject_key == str(anon_id), QuotaUsage.day == primary.day)
            .with_for_update()
        ).scalar_one_or_none() if primary else None
        if a:
            targets.append(a)
    for t in targets:
        t.accepted_jobs = max(0, t.accepted_jobs - (res.units or 1))
    res.status = "released"


def commit(db: Session, job_id: uuid.UUID) -> None:
    res = db.execute(select(QuotaReservation).where(QuotaReservation.job_id == job_id)).scalar_one_or_none()
    if res and res.status == "held":
        res.status = "committed"
