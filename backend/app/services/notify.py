"""Admin email notifications (Admin → Email → Notifications).

Event-driven: new privacy request, security events (two-factor turned off or reset, roles changed,
admin allow list changed). Periodic (every 5 minutes, run by the API because the worker has no
internet access): failed jobs, failed logins, low disk, queue backlog. Each event type has a
cooldown so a problem produces one email, not hundreds. Emails never contain user emails, file
names or other personal data.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, Job, JobState

log = logging.getLogger("kc.notify")

EVENT_FLAGS = {"privacy_request": "privacy_requests", "security": "security_events", "plan_request": "plan_requests"}


def recipients(cfg: dict) -> list[str]:
    return [r.strip() for r in (cfg.get("recipients") or "").split(",") if r.strip()]


def _cooldown_ok(event: str, minutes: int) -> bool:
    try:
        from app.services.ratelimit import get_redis

        return bool(get_redis().set(f"kc:notify:{event}", "1", nx=True, ex=max(60, minutes * 60)))
    except Exception:  # noqa: BLE001
        return True


def notify(db: Session, event: str, title: str, body: str, *, cooldown_key: str | None = None, force: bool = False) -> int:
    """Send an admin notification if the rule is on. Returns the number of emails sent."""
    from app.services import email, settings_store

    cfg = settings_store.get(db, "notifications")
    if not force:
        if not cfg.get("enabled"):
            return 0
        flag = EVENT_FLAGS.get(event)
        if flag and not cfg.get(flag):
            return 0
        if cooldown_key and not _cooldown_ok(cooldown_key, int(cfg.get("cooldown_minutes") or 60)):
            return 0
    to = recipients(cfg)
    if not to:
        return 0
    subject, text = email.render(db, "admin_notification", title=title, body=body)
    return sum(1 for r in to if email.send(r, subject, text))


def notify_in_new_session(event: str, title: str, body: str, cooldown_key: str | None = None) -> None:
    """For BackgroundTasks: runs after the response with its own DB session."""
    from app.db import get_sessionmaker

    try:
        with get_sessionmaker()() as db:
            notify(db, event, title, body, cooldown_key=cooldown_key)
    except Exception:  # noqa: BLE001
        log.exception("notification failed")


def periodic_check(db: Session, queue_length: int | None, free_mb: int) -> list[str]:
    """Evaluate threshold rules; returns the events that fired (for tests and logs)."""
    from app.services import settings_store

    cfg = settings_store.get(db, "notifications")
    if not cfg.get("enabled") or not recipients(cfg):
        return []
    hour = datetime.now(timezone.utc) - timedelta(hours=1)
    fired: list[str] = []
    checks = []
    if n := int(cfg.get("job_failures_per_hour") or 0):
        failed = db.scalar(select(func.count()).select_from(Job).where(Job.state == JobState.FAILED, Job.finished_at > hour)) or 0
        if failed >= n:
            checks.append(("job_failures", f"{failed} jobs failed in the last hour",
                           f"{failed} jobs failed in the last hour (threshold {n}). Check Admin → System → Logs and Jobs."))
    if n := int(cfg.get("failed_logins_per_hour") or 0):
        bad = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.login_failed",
                                                                          AuditLog.created_at > hour)) or 0
        if bad >= n:
            checks.append(("failed_logins", f"{bad} failed sign-ins in the last hour",
                           f"{bad} failed sign-ins in the last hour (threshold {n}). This may be a password-guessing attack; "
                           "the audit log shows pseudonymised sources you can block under Admin → Security."))
    if (n := int(cfg.get("disk_free_below_mb") or 0)) and free_mb < n:
        checks.append(("disk_low", f"Low disk space: {free_mb} MB free",
                       f"Only {free_mb} MB of disk space is free (threshold {n} MB). New uploads are refused below the safety floor."))
    if (n := int(cfg.get("queue_length_above") or 0)) and queue_length is not None and queue_length > n:
        checks.append(("queue_backlog", f"Job queue backlog: {queue_length} waiting",
                       f"{queue_length} jobs are waiting (threshold {n}). Check that the worker is running (Admin → System)."))
    from app.services import tasks

    for t in tasks.overdue(db):
        checks.append((f"task_overdue:{t['name']}", f"Scheduled task overdue: {t['label']}",
                       f"'{t['label']}' ({t['schedule']}) has not succeeded since {t['last_ok_at'] or 'it was first recorded'}. "
                       "Check Admin → System → Scheduled tasks and the log under /var/log/knowledgecrate on the host."))
    for event, title, body in checks:
        if notify(db, event, title, body, cooldown_key=event):
            fired.append(event)
    return fired
