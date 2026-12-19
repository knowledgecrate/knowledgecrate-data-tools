from __future__ import annotations

from celery import Celery

from app.config import get_settings

s = get_settings()
celery = Celery("knowledgecrate", broker=s.redis_url, backend=None, include=["app.worker.tasks"])
celery.conf.update(
    task_acks_late=True,  # survive worker crash/restart: task is redelivered
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    worker_concurrency=max(1, min(s.worker_concurrency, 4)),
    worker_max_tasks_per_child=50,  # recycle to bound memory growth
    worker_max_memory_per_child=1_500_000,  # KiB
    task_time_limit=s.job_timeout_seconds + 30,
    task_soft_time_limit=s.job_timeout_seconds,
    # "priority": the worker always takes from the first queue it lists (jobs_priority) before the next (jobs)
    broker_transport_options={"visibility_timeout": s.job_timeout_seconds * 4, "queue_order_strategy": "priority"},
    timezone=s.timezone,
    enable_utc=True,
    task_default_queue="jobs",
    task_create_missing_queues=True,
    beat_schedule={
        "cleanup": {"task": "kc.cleanup", "schedule": 300.0},
        "reconcile": {"task": "kc.reconcile", "schedule": 120.0},
    },
)


from celery.signals import after_setup_logger  # noqa: E402


@after_setup_logger.connect
def _buffer_logs(logger, **_kw):
    """Worker log lines also go to the admin log viewer (redacted, see services/logbuffer.py)."""
    from app.services.logbuffer import install

    install("worker")
