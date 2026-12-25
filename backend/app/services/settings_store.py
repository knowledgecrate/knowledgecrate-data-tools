"""Runtime settings stored in app_settings, with config defaults as fallback."""
from __future__ import annotations

import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AppSetting

_cache: dict[str, tuple[float, Any]] = {}
_TTL = 15.0
# Cross-process invalidation: every write bumps a Redis counter; each process checks it at most
# every few seconds and drops its local cache when it changes. Redis being down only means the
# 15 s TTL applies.
EPOCH_KEY = "kc:cache_epoch"
_EPOCH_CHECK = 3.0
_epoch: dict[str, Any] = {"seen": None, "checked": 0.0}
THEMES = ("neon", "ocean", "sunset", "forest", "mono")


def _check_epoch(now: float) -> None:
    if now - _epoch["checked"] < _EPOCH_CHECK:
        return
    _epoch["checked"] = now
    try:
        from app.services.ratelimit import get_redis

        cur = get_redis().get(EPOCH_KEY)
    except Exception:  # noqa: BLE001
        return
    if cur != _epoch["seen"]:
        _epoch["seen"] = cur
        _cache.clear()
        from app.services import iprules

        iprules.invalidate()


def bump_epoch() -> None:
    """Tell every API/worker process to drop cached settings and IP rules."""
    _cache.clear()
    from app.services import iprules

    iprules.invalidate()
    try:
        from app.services.ratelimit import get_redis

        get_redis().incr(EPOCH_KEY)
    except Exception:  # noqa: BLE001
        pass


def defaults() -> dict[str, dict]:
    s = get_settings()
    return {
        "limits": {
            "max_upload_mb": s.max_upload_mb,
            "max_files_per_job": s.max_files_per_job,
            "ocr_max_pages": s.ocr_max_pages,
            "retention_minutes": s.retention_minutes,
            "anon_daily_jobs": s.anon_daily_jobs,
            "user_daily_jobs": s.user_daily_jobs,
            "job_timeout_seconds": s.job_timeout_seconds,
            "max_queue_length": s.max_queue_length,
            "api_daily_jobs": 20,  # jobs a day through the API for a free verified account (0 = no API access)
        },
        "analytics": {
            "umami_enabled": False,
            "umami_script_url": "",
            "umami_website_id": "",
            "ga4_enabled": False,
            "ga4_measurement_id": "",
            "custom_script_enabled": False,  # super-admin only, see docs/ANALYTICS.md
            "custom_script_url": "",  # https URL only; its host must also be in CSP_EXTRA_SCRIPT_SRC
        },
        "privacy": {
            "policy_version": "2026-12-19",
            "legal_name": "",  # person or company that runs the site; shown on the legal pages when filled in
            "postal_address": "",
            "grievance_officer_name": "",
            "grievance_email": "privacy@knowledgecrate.in",
            "honor_gpc": True,
        },
        "branding": {"site_name": "KnowledgeCrate", "tagline": "Every file tool you need. Private by default.", "theme": "neon"},
        "registration": {"enabled": True, "magic_links_enabled": True, "google_oauth_enabled": False},
        # SMTP set from the admin UI (super admin). Empty host = use .env / secret file settings.
        "smtp": {"host": "", "port": 587, "username": "", "security": "starttls", "mail_from": "", "password_enc": ""},
        "notifications": {
            "enabled": False,
            "recipients": "",  # comma-separated admin email addresses
            "privacy_requests": True,
            "security_events": True,
            "job_failures_per_hour": 5,  # 0 = off
            "failed_logins_per_hour": 50,  # 0 = off
            "disk_free_below_mb": 10240,  # 0 = off
            "queue_length_above": 20,  # 0 = off
            "plan_requests": True,
            "cooldown_minutes": 60,
        },
        "security": {"admin_ip_allowlist": False},
        # Jobs API with personal API keys (see docs/API_REFERENCE.md). Off = every key is refused.
        "api": {"enabled": True, "webhooks_free": False, "webhooks_paid": True},  # webhooks: for jobs made with API keys
        # Malware scanning of uploads with ClamAV (services/malware.py). When the scanner can't be reached:
        # block uploads (safer) or accept them unscanned (keeps the site working); either way it's logged.
        "malware": {"scan_uploads": True, "block_when_unavailable": False},
        # Workflows (chains of tools). "free_*" applies to visitors and free accounts, "paid_*" to any paid plan.
        # batch files: how many files a run that starts with a one-file-at-a-time step may take.
        "workflows": {"enabled": True, "free_max_steps": 3, "paid_max_steps": 10, "free_batch_files": 1,
                      "paid_batch_files": 20, "free_saved": 0, "paid_saved": 50,
                      "free_conditions": False, "paid_conditions": True},
        # Email automation (services/mail_automation.py): a paid account connects one mailbox (IMAP, read-only)
        # and rules run a saved workflow on matching emails. Sizes in MB; check_minutes: how often each mailbox is read.
        "mail": {"enabled": True, "free": False, "paid": True, "check_minutes": 5, "max_rules": 10,
                 "max_message_mb": 20, "max_per_check": 10, "attach_max_mb": 10},
        # Internal (not in the admin UI): ECB euro reference rates for the currency converter (services/fx.py).
        "fx_rates": {"date": "", "rates": {}, "fetched_at": ""},
        # Paid plans. Off until the owner turns the pricing page on; there is no online checkout yet:
        # signed-in users request a plan and an admin grants a prepaid pass after payment.
        # GST for paid plans (Admin → Plans → GST; services/gst.py). Off = prices shown and charged as they are.
        # prices_include_gst False = GST is added on top of the plan price.
        "tax": {"gst_registered": False, "gstin": "", "state_code": "", "sac_code": "", "gst_rate_percent": 18,
                "prices_include_gst": False, "invoice_prefix": "KC"},  # invoice numbers: KC/26-27/0001
        "plans": {
            "pricing_page_enabled": False,
            "request_instructions": "Online payment isn't available yet. Send a request and we'll email you payment "
                                    "details (UPI or bank transfer). Your plan starts as soon as the payment is confirmed.",
        },
    }


def get(db: Session, key: str) -> dict:
    now = time.monotonic()
    _check_epoch(now)
    hit = _cache.get(key)
    if hit and now - hit[0] < _TTL:
        return hit[1]
    base = dict(defaults().get(key, {}))
    row = db.execute(select(AppSetting).where(AppSetting.key == key)).scalar_one_or_none()
    if row:
        base.update(row.value)
    _cache[key] = (now, base)
    return base


def put(db: Session, key: str, value: dict, user_id=None) -> dict:
    allowed = defaults().get(key)
    if allowed is None:
        raise KeyError(key)
    unknown = set(value) - set(allowed)
    if unknown:
        raise ValueError(f"Unknown setting(s): {', '.join(sorted(unknown))}")
    row = db.get(AppSetting, key)
    merged = {**(row.value if row else {}), **value}
    if row:
        row.value = merged
        row.updated_by = user_id
    else:
        db.add(AppSetting(key=key, value=merged, updated_by=user_id))
    db.flush()
    after_commit_bump(db)
    return get(db, key)


def cached(key: str, build):
    """Per-process cache for public, non-personal responses (catalogue, site config). Same TTL and
    cross-process invalidation as settings: any change to the models below clears it everywhere."""
    now = time.monotonic()
    _check_epoch(now)
    hit = _cache.get(key)
    if hit and now - hit[0] < _TTL:
        return hit[1]
    value = build()
    _cache[key] = (now, value)
    return value


def _public_change(session: Session, _ctx) -> None:
    from app.models import FAQ, Announcement, AppSetting, Plan, SEOMetadata, Tool, ToolCategory

    types = (Tool, ToolCategory, Announcement, FAQ, SEOMetadata, AppSetting, Plan)  # Plan: Pro retention in /site
    if any(isinstance(o, types) for o in (*session.new, *session.dirty, *session.deleted)):
        after_commit_bump(session)


def install_invalidation() -> None:
    """Clear cached public data whenever an admin changes the catalogue, content, SEO or settings."""
    from sqlalchemy import event

    if not event.contains(Session, "after_flush", _public_change):
        event.listen(Session, "after_flush", _public_change)


install_invalidation()


def after_commit_bump(db: Session) -> None:
    """Broadcast cache invalidation once the current transaction commits."""
    from sqlalchemy import event

    _cache.clear()
    event.listen(db, "after_commit", lambda _s: bump_epoch(), once=True)
