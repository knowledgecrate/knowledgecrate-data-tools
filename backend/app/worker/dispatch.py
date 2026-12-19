from __future__ import annotations

import logging
import uuid

log = logging.getLogger("kc.dispatch")


QUEUES = ("jobs_priority", "jobs")  # worker consumes in this order (paid plans first)


def queue_length(r) -> int:
    return sum(r.llen(q) for q in QUEUES)


def enqueue(job_id: uuid.UUID, priority: bool = False, long: bool = False) -> None:
    """Send a job to Celery. If Redis is down the job stays QUEUED in PostgreSQL
    and the reconciler re-sends it later, so nothing is lost. `long`: a workflow, which runs several
    tools in a row and gets its own (longer) time limit."""
    from app.config import get_settings
    from app.worker.celery_app import celery

    limits = {}
    if long:
        t = get_settings().workflow_timeout_seconds
        limits = {"soft_time_limit": t, "time_limit": t + 30}
    try:
        celery.send_task("kc.process_job", args=[str(job_id)], task_id=f"job-{job_id}",
                         queue=QUEUES[0] if priority else QUEUES[1], **limits)
    except Exception as e:  # noqa: BLE001
        log.warning("enqueue failed for %s (%s); reconciler will retry", job_id, type(e).__name__)
