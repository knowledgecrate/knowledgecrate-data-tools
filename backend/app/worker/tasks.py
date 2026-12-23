from __future__ import annotations

import json
import logging
import os
import shutil
import time
import uuid
from datetime import datetime, timedelta, timezone

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import delete, or_, select, update

from app.db import get_sessionmaker
from app.models import (
    AnonymousSession,
    FileRole,
    Job,
    JobFile,
    JobState,
    MagicLink,
    MailRun,
    OTPCode,
    PasswordResetToken,
    UserSession,
    WebhookDelivery,
    WorkflowNotice,
)
from app.services import quota, storage
from app.services.jobs import transition
from app.services.validation import ValidationFailed
from app.tools.registry import TOOLS_BY_SLUG
from app.worker.celery_app import celery
from app.worker.processors import PROCESSORS, In
from app.worker.sandbox import ToolError

WORKFLOW_SLUG = "workflow"  # = services.workflows.SLUG (not imported: keeps the worker's imports small)

log = logging.getLogger("kc.worker")
MAX_ATTEMPTS = 3


def _scrub_steps(steps: list) -> list:
    out = []
    for st in steps:
        t = TOOLS_BY_SLUG.get(st.get("tool"))
        secret = {o.name for o in t.options if o.type == "password"} if t else set()
        out.append({**st, "options": {k: v for k, v in st.get("options", {}).items() if k not in secret}})
    return out


def _scrub_secrets(job: Job) -> None:
    if job.tool_slug == WORKFLOW_SLUG:
        opts = {**job.options, "steps": _scrub_steps(job.options.get("steps", []))}
        if b := job.options.get("branch"):
            opts["branch"] = {**b, **{k: {**b[k], "steps": _scrub_steps(b[k].get("steps", []))} for k in ("yes", "no") if k in b}}
        job.options = opts
        return
    tool = TOOLS_BY_SLUG.get(job.tool_slug)
    if tool:
        secret = {o.name for o in tool.options if o.type == "password"}
        if secret & set(job.options):
            job.options = {k: v for k, v in job.options.items() if k not in secret}


def _queue_webhooks(db, job: Job) -> None:
    """API jobs: record webhook deliveries with the job's final state (sent later by the API).
    In a savepoint, so a problem here can never undo the job's result."""
    if not job.api_key_id:
        return
    try:
        from app.services import webhooks

        with db.begin_nested():
            webhooks.queue_for_job(db, job)
    except Exception:  # noqa: BLE001
        log.exception("could not queue webhooks for job %s", job.id)


def _set_progress(jid: uuid.UUID, text: str) -> None:
    with get_sessionmaker()() as db:
        db.execute(update(Job).where(Job.id == jid, Job.state == JobState.PROCESSING).values(progress=text[:120]))
        db.commit()


@celery.task(name="kc.process_job")
def process_job(job_id: str) -> None:
    SessionLocal = get_sessionmaker()
    jid = uuid.UUID(job_id)
    with SessionLocal() as db:
        job = db.execute(select(Job).where(Job.id == jid).with_for_update()).scalar_one_or_none()
        if not job:
            return
        if job.state == JobState.PROCESSING:
            # redelivered after a worker crash/restart
            if job.attempts >= MAX_ATTEMPTS:
                job.error_message = "Processing failed repeatedly."
                transition(db, job, JobState.FAILED, "max attempts")
                quota.release(db, job.id, job.user_id, job.anon_session_id, None)
                _scrub_secrets(job)
                _queue_webhooks(db, job)
                db.commit()
                return
            transition(db, job, JobState.QUEUED, "retry after worker restart")
        if job.state != JobState.QUEUED:
            return  # cancelled, expired or already done: idempotent no-op
        tool = TOOLS_BY_SLUG.get(job.tool_slug)
        transition(db, job, JobState.PROCESSING)
        db.commit()
        inputs = [In(storage.resolve(f.storage_path), f.original_name, f.mime_type)
                  for f in sorted(job.files, key=lambda f: f.position) if f.role == FileRole.INPUT]
        options = dict(job.options)
        slug = job.tool_slug

    work = storage.job_dir("work", jid)
    started = time.monotonic()
    error: str | None = None
    user_fault = False
    outputs = []
    try:
        if slug == WORKFLOW_SLUG:
            from app.worker import workflow

            outputs = workflow.run(options["steps"], inputs, work, lambda s: _set_progress(jid, s), options.get("branch"))
        elif not tool or tool.processor not in PROCESSORS:
            raise RuntimeError("processor missing")
        else:
            outputs = PROCESSORS[tool.processor](inputs, options, work)
    except (ToolError, ValidationFailed) as e:
        error, user_fault = str(e), True
    except SoftTimeLimitExceeded:
        error = "Processing took too long and was stopped."
    except MemoryError:
        error = "The file needs more memory than this server allows."
    except Exception:  # noqa: BLE001
        log.exception("job %s (%s) crashed", jid, slug)
        error = "Processing failed due to an internal error. You were not charged for this job."

    with SessionLocal() as db:
        job = db.execute(select(Job).where(Job.id == jid).with_for_update()).scalar_one()
        if job.state != JobState.PROCESSING:  # cancelled meanwhile
            shutil.rmtree(work, ignore_errors=True)
            return
        if error:
            job.error_message = error[:500]
            job.error_code = "user_input" if user_fault else "internal"
            transition(db, job, JobState.FAILED, error)
            if user_fault:
                quota.commit(db, job.id)
            else:
                quota.release(db, job.id, job.user_id, job.anon_session_id, None)
        else:
            out_dir = storage.job_dir("outputs", jid)
            for pos, o in enumerate(outputs):
                fid = uuid.uuid4().hex
                dest = out_dir / fid
                shutil.move(str(o.path), dest)
                os.chmod(dest, 0o640)
                db.add(JobFile(job_id=jid, role=FileRole.OUTPUT, position=pos,
                               storage_path=str(dest.relative_to(storage.root())), original_name=o.name,
                               mime_type=o.mime, size_bytes=dest.stat().st_size))
            note = getattr(outputs, "note", None)
            job.result_note = note[:500] if note else None
            if (notice := getattr(outputs, "notice", None)) and job.user_id:
                db.add(WorkflowNotice(user_id=job.user_id, job_id=job.id,
                                      payload={**notice, "name": str(job.options.get("name") or "Workflow")[:80]}))
            transition(db, job, JobState.COMPLETED, f"{time.monotonic() - started:.1f}s")
            quota.commit(db, job.id)
        _scrub_secrets(job)
        _queue_webhooks(db, job)
        db.commit()
    shutil.rmtree(work, ignore_errors=True)
    # inputs are no longer needed once processing ends
    shutil.rmtree(storage.root() / "uploads" / job_id, ignore_errors=True)


def _queued_task_ids() -> set[str]:
    """Task ids currently waiting in or reserved from the Redis broker."""
    import redis

    from app.config import get_settings

    r = redis.Redis.from_url(get_settings().redis_url, socket_timeout=3)
    ids: set[str] = set()
    from app.worker.dispatch import QUEUES

    raw = [m for q in QUEUES for m in r.lrange(q, 0, -1)] + list(r.hvals("unacked"))
    for m in raw:
        try:
            msg = json.loads(m)
            if isinstance(msg, list):  # unacked entries are [message, exchange, routing_key]
                msg = msg[0]
            ids.add(msg["headers"]["id"])
        except Exception:  # noqa: BLE001
            continue
    return ids


@celery.task(name="kc.reconcile")
def reconcile() -> int:
    """Re-send QUEUED jobs whose broker message was lost (e.g. Redis restart)."""
    from app.worker.dispatch import enqueue

    now = datetime.now(timezone.utc)
    try:
        present = _queued_task_ids()
    except Exception:  # noqa: BLE001
        return 0
    n = 0
    with get_sessionmaker()() as db:
        rows = db.execute(select(Job.id, Job.priority, Job.tool_slug).where(
            or_(
                (Job.state == JobState.QUEUED) & (Job.queued_at < now - timedelta(minutes=1)),
                (Job.state == JobState.PROCESSING) & (Job.started_at < now - timedelta(minutes=15)),
            ))).all()
    for jid, prio, slug in rows:
        if f"job-{jid}" not in present:
            enqueue(jid, prio, long=slug == WORKFLOW_SLUG)
            n += 1
    return n


@celery.task(name="kc.cleanup")
def cleanup() -> dict:
    now = datetime.now(timezone.utc)
    stats = {"expired": 0, "abandoned": 0, "orphans": 0, "purged_rows": 0}
    SessionLocal = get_sessionmaker()
    with SessionLocal() as db:
        # 1. abandoned uploads
        stale = db.execute(select(Job).where(
            Job.state.in_([JobState.CREATED, JobState.UPLOADING, JobState.VALIDATING]),
            Job.created_at < now - timedelta(minutes=30)).with_for_update(skip_locked=True)).scalars().all()
        for job in stale:
            job.error_message = "Upload did not complete."
            transition(db, job, JobState.FAILED, "abandoned")
            stats["abandoned"] += 1
        db.commit()

        # 2. expire finished jobs past retention, skipping leased files
        due = db.execute(select(Job).where(
            Job.state.in_([JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED]),
            Job.expires_at < now).with_for_update(skip_locked=True).limit(500)).scalars().all()
        for job in due:
            if any(f.lease_until and f.lease_until > now for f in job.files):
                continue  # being downloaded right now; try next run
            storage.remove_job_dirs(job.id)
            for f in job.files:
                f.deleted_at = f.deleted_at or now
            transition(db, job, JobState.EXPIRED, "retention")
            stats["expired"] += 1
        db.commit()

        # 3. orphaned directories (no job row, or job already expired) older than an hour
        active_ids = {str(i) for i in db.execute(select(Job.id).where(Job.state != JobState.EXPIRED)).scalars()}
        for kind in ("uploads", "outputs", "work"):
            base = storage.root() / kind
            if not base.exists():
                continue
            for d in base.iterdir():
                if d.name not in active_ids and now.timestamp() - d.stat().st_mtime > 3600:
                    shutil.rmtree(d, ignore_errors=True)
                    stats["orphans"] += 1
        tmp = storage.root() / "tmp"
        if tmp.exists():
            for p in tmp.iterdir():
                if now.timestamp() - p.stat().st_mtime > 7200:
                    if p.is_dir():
                        shutil.rmtree(p, ignore_errors=True)
                    else:
                        p.unlink(missing_ok=True)

        # 4. metadata retention: anonymous job records 30 days, account job history 180 days
        for stmt in (
            delete(Job).where(Job.state == JobState.EXPIRED, Job.user_id.is_(None), Job.created_at < now - timedelta(days=30)),
            delete(Job).where(Job.state == JobState.EXPIRED, Job.created_at < now - timedelta(days=180)),
            delete(AnonymousSession).where(AnonymousSession.expires_at < now - timedelta(days=31)),
            delete(OTPCode).where(OTPCode.expires_at < now - timedelta(days=1)),
            delete(MagicLink).where(MagicLink.expires_at < now - timedelta(days=1)),
            delete(PasswordResetToken).where(PasswordResetToken.expires_at < now - timedelta(days=1)),
            delete(UserSession).where(UserSession.expires_at < now - timedelta(days=30)),
            delete(WebhookDelivery).where(WebhookDelivery.created_at < now - timedelta(days=7)),
            delete(WorkflowNotice).where(WorkflowNotice.created_at < now - timedelta(days=7)),
            delete(MailRun).where(MailRun.created_at < now - timedelta(days=7)),
        ):
            stats["purged_rows"] += db.execute(stmt).rowcount or 0
        db.commit()
    log.info("cleanup %s", stats)
    return stats
