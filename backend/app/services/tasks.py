"""Results of host maintenance tasks run from cron (scripts/cron-run.sh → `app.cli record-task`).

Stored in app_settings under one key so Admin → System can show them and the periodic notifier can
warn when a task failed or stopped running. Details are redacted and truncated before storage.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import AppSetting

KEY = "scheduled_tasks"
# name -> (label, schedule shown to admins, max age of the last success before it counts as overdue;
# None: runs on demand, never overdue)
KNOWN: dict[str, tuple[str, str, timedelta | None]] = {
    "backup": ("Database and configuration backup", "daily 21:00 UTC", timedelta(hours=26)),
    "offsite_backup": ("Encrypted off-site copy of the backups", "daily 21:40 UTC", timedelta(hours=26)),
    "analytics_retention": ("Analytics retention (Umami)", "monthly, 1st 21:45 UTC", timedelta(days=32)),
    "docker_prune": ("Remove unused Docker images", "weekly, Sunday 22:15 UTC", timedelta(days=8)),
    "tests": ("Automatic tests (scripts/ci.sh)", "after every commit and before every deploy", None),
}
STATUSES = ("ok", "failed")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _read(db: Session) -> dict:
    row = db.get(AppSetting, KEY)
    return dict(row.value) if row else {}


def record(db: Session, name: str, status: str, detail: str = "", duration_s: int | None = None) -> dict:
    """Store one run. On failure, alert the admins (if notifications are on). Commits."""
    from app.services import logbuffer, notify

    if name not in KNOWN:
        raise ValueError(f"unknown task {name!r}; known: {', '.join(KNOWN)}")
    if status not in STATUSES:
        raise ValueError("status must be ok or failed")
    detail = logbuffer.redact(detail.strip())[-500:]
    at = _now().isoformat()
    data = _read(db)
    entry = dict(data.get(name) or {})
    entry.update(last_run_at=at, last_status=status, detail=detail, duration_s=duration_s)
    if status == "ok":
        entry["last_ok_at"] = at
    data[name] = entry
    row = db.get(AppSetting, KEY)
    if row:
        row.value = data
    else:
        db.add(AppSetting(key=KEY, value=data))
    db.commit()
    if status == "failed":
        label = KNOWN[name][0]
        notify.notify(db, "ops", f"Scheduled task failed: {label}",
                      f"The scheduled task '{label}' failed on the server.\n\nLast output:\n{detail or '(none)'}\n\n"
                      f"Full log: /var/log/knowledgecrate/{name}.log on the host.", cooldown_key=f"task:{name}")
    return entry


def status(db: Session) -> list[dict]:
    data, now = _read(db), _now()
    out = []
    for name, (label, schedule, max_age) in KNOWN.items():
        e = data.get(name) or {}
        last_ok = datetime.fromisoformat(e["last_ok_at"]) if e.get("last_ok_at") else None
        # Never-run tasks are not "overdue": cron may simply not be installed yet (the UI says so).
        overdue = bool(e) and max_age is not None and (last_ok is None or now - last_ok > max_age)
        out.append({"name": name, "label": label, "schedule": schedule, "last_run_at": e.get("last_run_at"),
                    "last_status": e.get("last_status"), "last_ok_at": e.get("last_ok_at"), "detail": e.get("detail"),
                    "duration_s": e.get("duration_s"), "overdue": overdue})
    return out


def overdue(db: Session) -> list[dict]:
    return [t for t in status(db) if t["overdue"]]
