from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import ACTIVE_JOB_STATES, Job, JobEvent, JobState

ALLOWED = {
    JobState.CREATED: {JobState.UPLOADING, JobState.FAILED, JobState.CANCELLED, JobState.EXPIRED},
    JobState.UPLOADING: {JobState.VALIDATING, JobState.FAILED, JobState.CANCELLED, JobState.EXPIRED},
    JobState.VALIDATING: {JobState.QUEUED, JobState.FAILED, JobState.CANCELLED},
    JobState.QUEUED: {JobState.PROCESSING, JobState.FAILED, JobState.CANCELLED, JobState.QUEUED},
    JobState.PROCESSING: {JobState.COMPLETED, JobState.FAILED, JobState.QUEUED, JobState.CANCELLED},
    JobState.COMPLETED: {JobState.EXPIRED},
    JobState.FAILED: {JobState.EXPIRED},
    JobState.CANCELLED: {JobState.EXPIRED},
    JobState.EXPIRED: set(),
}


class IllegalTransition(RuntimeError):
    pass


def transition(db: Session, job: Job, to: JobState, message: str | None = None) -> None:
    if to not in ALLOWED[job.state]:
        raise IllegalTransition(f"{job.state} -> {to}")
    now = datetime.now(timezone.utc)
    if to == JobState.EXPIRED:
        forget(db, job)  # before this event is added, so its reason stays
    db.add(JobEvent(job_id=job.id, from_state=job.state.value, to_state=to.value, message=(message or "")[:500] or None))
    job.state = to
    if to == JobState.QUEUED:
        job.queued_at = now
    elif to == JobState.PROCESSING:
        job.started_at = now
        job.attempts += 1
    elif to in (JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED):
        job.finished_at = now


def forget(db: Session, job: Job) -> None:
    """Once a job's files are gone (expiry or "delete my files"), nothing personal about them stays in
    the record that is kept for the 30/180-day history: file names become "file.<ext>", checksums go,
    typed options (words to redact, watermark text, boxes…) and error texts are cleared. What remains:
    tool, status, sizes, file types and times (and a workflow's name and tool list, shown in history)."""
    import os

    for f in job.files:
        ext = os.path.splitext(f.original_name)[1].lower()[:10]
        f.original_name, f.sha256 = "file" + (ext if ext.isascii() and ext[1:].isalnum() else ""), None
    if job.tool_slug == "workflow":
        job.options = {"name": job.options.get("name"), "steps": [{"tool": st.get("tool")} for st in job.options.get("steps", [])]}
    else:
        job.options = {}
    job.error_message = None
    job.result_note = None
    job.progress = None
    db.execute(update(JobEvent).where(JobEvent.job_id == job.id).values(message=None))


def is_active(job: Job) -> bool:
    return job.state in ACTIVE_JOB_STATES
