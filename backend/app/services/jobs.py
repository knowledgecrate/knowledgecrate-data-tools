from __future__ import annotations

from datetime import datetime, timezone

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
    db.add(JobEvent(job_id=job.id, from_state=job.state.value, to_state=to.value, message=(message or "")[:500] or None))
    job.state = to
    if to == JobState.QUEUED:
        job.queued_at = now
    elif to == JobState.PROCESSING:
        job.started_at = now
        job.attempts += 1
    elif to in (JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED):
        job.finished_at = now


def is_active(job: Job) -> bool:
    return job.state in ACTIVE_JOB_STATES
