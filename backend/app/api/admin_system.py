"""Admin: worker & queue status, caches, application logs, quota resets."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.api.auth import audit
from app.db import get_db
from app.deps import Identity, admin_ip_guard, require_permission
from app.models import Job, JobState, QuotaUsage
from app.services import logbuffer, quota, settings_store, tasks
from app.services.ratelimit import get_redis
from app.worker.dispatch import queue_length

router = APIRouter(prefix="/api/v1/admin/system", tags=["admin"], dependencies=[Depends(admin_ip_guard)])


def now() -> datetime:
    return datetime.now(timezone.utc)


@router.get("/worker")
def worker_status(ident: Identity = Depends(require_permission("system.view")), db: Session = Depends(get_db)):
    from app.worker.celery_app import celery

    workers: dict = {}
    try:
        insp = celery.control.inspect(timeout=1.0)
        for name, reply in (insp.ping() or {}).items():
            workers[name] = {"online": reply.get("ok") == "pong", "active": [], "processed": None}
        for name, tasks in (insp.active() or {}).items():
            workers.setdefault(name, {"online": True, "processed": None})["active"] = [
                {"task": t.get("name"), "job_id": (t.get("args") or [None])[0] if t.get("name") == "kc.process_job" else None,
                 "started": t.get("time_start")} for t in tasks]
        for name, st in (insp.stats() or {}).items():
            w = workers.setdefault(name, {"online": True, "active": []})
            w["processed"] = sum((st.get("total") or {}).values())
            w["concurrency"] = (st.get("pool") or {}).get("max-concurrency")
            w["uptime_s"] = st.get("uptime")
    except Exception as e:  # noqa: BLE001
        workers = {"error": {"online": False, "message": type(e).__name__}}
    try:
        queue_len = queue_length(get_redis())
    except Exception:  # noqa: BLE001
        queue_len = None
    oldest = db.scalar(select(func.min(Job.created_at)).where(Job.state == JobState.QUEUED))
    day = now() - timedelta(days=1)
    dur = func.extract("epoch", Job.finished_at - Job.started_at)
    rows = db.execute(
        select(Job.tool_slug, func.count(), func.avg(dur), func.percentile_cont(0.95).within_group(dur))
        .where(Job.finished_at > day, Job.started_at.is_not(None), Job.state == JobState.COMPLETED)
        .group_by(Job.tool_slug).order_by(func.count().desc())).all()
    states = dict(db.execute(select(Job.state, func.count()).where(Job.created_at > day).group_by(Job.state)).all())
    return {
        "workers": workers,
        "queue_length": queue_len,
        "oldest_queued_seconds": int((now() - oldest).total_seconds()) if oldest else None,
        "last_24h": {k.value: v for k, v in states.items()},
        "durations_24h": [{"tool": t, "count": c, "avg_s": round(float(a or 0), 1), "p95_s": round(float(p or 0), 1)} for t, c, a, p in rows],
    }


@router.get("/usage")
def usage(days: int = Query(14, ge=1, le=90), ident: Identity = Depends(require_permission("system.view")),
          db: Session = Depends(get_db)):
    """Jobs per day (website vs API, failed), top tools with failure rates, malware scanning."""
    from app.models import AuditLog, MalwareScanResult
    from app.services import malware

    tz = quota.ZoneInfo(quota.get_settings().timezone)
    since = now() - timedelta(days=days)
    day = func.date(func.timezone(str(tz), Job.created_at))
    failed = func.count().filter(Job.state == JobState.FAILED)
    per_day = db.execute(select(day, func.count(), func.count().filter(Job.api_key_id.is_not(None)), failed)
                         .where(Job.created_at > since).group_by(day).order_by(day)).all()
    tools = db.execute(select(Job.tool_slug, func.count(), failed, func.count().filter(Job.api_key_id.is_not(None)))
                       .where(Job.created_at > since).group_by(Job.tool_slug).order_by(func.count().desc()).limit(25)).all()
    scans = dict(db.execute(select(MalwareScanResult.verdict, func.count()).where(MalwareScanResult.scanned_at > since)
                            .group_by(MalwareScanResult.verdict)).all())
    blocked = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "upload.malware_blocked",
                                                                         AuditLog.created_at > since)) or 0
    ver = malware.version() if malware.available() else None
    return {
        "days": days,
        "per_day": [{"day": d.isoformat(), "jobs": n, "api": a, "failed": f} for d, n, a, f in per_day],
        "tools": [{"tool": t, "jobs": n, "failed": f, "api": a, "failure_rate": round(f / n, 3) if n else 0} for t, n, f, a in tools],
        "malware": {"configured": malware.available(), "reachable": ver is not None, "version": ver,
                    "enabled": bool(settings_store.get(db, "malware").get("scan_uploads", True)),
                    "scanned": sum(scans.values()), "clean": scans.get("clean", 0), "errors": scans.get("error", 0),
                    "blocked": blocked},
    }


CACHE_PREFIXES = {
    "rate_limits": ("rl:*", "Rate-limit counters (per pseudonymised IP)"),
    "notification_cooldowns": ("kc:notify:*", "Notification cooldowns (one email per problem per cooldown)"),
    "logs": ("kc:logs", "Application log buffer"),
}


def _count(r, pattern: str, cap: int = 100_000) -> int:
    n = 0
    for _ in r.scan_iter(match=pattern, count=500):
        n += 1
        if n >= cap:
            break
    return n


@router.get("/cache")
def cache_status(ident: Identity = Depends(require_permission("system.view"))):
    try:
        r = get_redis()
        info = r.info("memory")
        keys = {name: {"keys": _count(r, pat), "description": desc} for name, (pat, desc) in CACHE_PREFIXES.items()}
        return {"redis_ok": True, "used_memory_mb": round(info.get("used_memory", 0) / 1048576, 1),
                "maxmemory_mb": round(info.get("maxmemory", 0) / 1048576, 1), "total_keys": r.dbsize(), "groups": keys,
                "settings_cache": "Per process, refreshed within ~3 seconds of a change (15 s at most if Redis is down)."}
    except Exception as e:  # noqa: BLE001
        return {"redis_ok": False, "error": type(e).__name__}


class CacheClearIn(BaseModel):
    target: str = Field(pattern=r"^(settings|rate_limits|notification_cooldowns|logs)$")


@router.post("/cache/clear")
def cache_clear(body: CacheClearIn, request: Request, ident: Identity = Depends(require_permission("system.manage")),
                db: Session = Depends(get_db)):
    removed = 0
    if body.target == "settings":
        settings_store.bump_epoch()
    else:
        r = get_redis()
        pattern = CACHE_PREFIXES[body.target][0]
        batch = []
        for k in r.scan_iter(match=pattern, count=500):
            batch.append(k)
            if len(batch) >= 500:
                removed += r.delete(*batch)
                batch = []
        if batch:
            removed += r.delete(*batch)
    audit(db, "admin.cache_clear", request, ident.user_id, target=body.target, removed=removed)
    db.commit()
    return {"ok": True, "removed": removed}


class QuotaResetIn(BaseModel):
    scope: str = Field(pattern=r"^(all|user|ip_hash)$")
    value: str | None = Field(None, max_length=64)


@router.post("/quota/reset")
def quota_reset(body: QuotaResetIn, request: Request, ident: Identity = Depends(require_permission("system.manage")),
                db: Session = Depends(get_db)):
    """Give today's daily allowance back (e.g. after an incident). Usage history is kept."""
    q = update(QuotaUsage).where(QuotaUsage.day == quota.today())
    if body.scope == "user":
        if not body.value:
            raise HTTPException(400, "Choose a user.")
        q = q.where(QuotaUsage.subject_type == "user", QuotaUsage.subject_key == body.value)
    elif body.scope == "ip_hash":
        if not body.value:
            raise HTTPException(400, "Enter the IP hash from the audit log.")
        q = q.where(QuotaUsage.subject_type == "ip", QuotaUsage.subject_key == body.value)
    n = db.execute(q.values(accepted_jobs=0)).rowcount
    audit(db, "admin.quota_reset", request, ident.user_id, scope=body.scope, rows=n)
    db.commit()
    return {"reset": n}


@router.get("/logs")
def logs(level: str | None = Query(None, pattern=r"^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$"), q: str | None = Query(None, max_length=100),
         limit: int = Query(300, ge=1, le=2000), ident: Identity = Depends(require_permission("system.view"))):
    try:
        return {"lines": logbuffer.read(limit, level, q), "kept": logbuffer.MAX_LINES}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"Log buffer unavailable ({type(e).__name__}).") from None


@router.get("/tasks")
def scheduled_tasks(ident: Identity = Depends(require_permission("system.view")), db: Session = Depends(get_db)):
    return {"tasks": tasks.status(db)}


@router.get("/db")
def db_status(ident: Identity = Depends(require_permission("system.view")), db: Session = Depends(get_db)):
    rows = db.execute(text("SELECT relname, n_live_tup FROM pg_stat_user_tables ORDER BY n_live_tup DESC LIMIT 15")).all()
    return {"size_mb": db.scalar(text("SELECT pg_database_size(current_database())/1048576")),
            "tables": [{"table": t, "rows": n} for t, n in rows]}
