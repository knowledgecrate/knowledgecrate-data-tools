"""Send the "email me" notes of finished workflows (queued by the worker, which has no internet).

Only to the account's own address, and only the workflow's name, the kind of check and how many files
went each way: never file names, file content or the words the check looked for.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import User, UserStatus, WorkflowNotice
from app.services import email, settings_store

log = logging.getLogger("kc.workflow_notices")
MAX_ATTEMPTS = 5


def summary(p: dict) -> str:
    total, yes, no = int(p.get("total", 0)), int(p.get("yes", 0)), int(p.get("no", 0))
    files = "file" if total == 1 else "files"
    return (f"{yes} of {total} {files} matched the check ({p.get('check', '')}) and {no} did not.\n"
            f"You asked to be emailed when files go the \"{' and '.join('If yes' if b == 'yes' else 'If no' for b in p.get('branches', []))}\" way.")


def send_due(SessionLocal, limit: int = 25) -> int:
    """API background loop: send pending notices. Rows are locked one at a time (SKIP LOCKED)."""
    done = 0
    for _ in range(limit):
        with SessionLocal() as db:
            n = db.execute(select(WorkflowNotice).where(
                WorkflowNotice.status == "pending", WorkflowNotice.next_attempt_at <= datetime.now(timezone.utc))
                .order_by(WorkflowNotice.next_attempt_at).limit(1).with_for_update(skip_locked=True)).scalar_one_or_none()
            if not n:
                break
            try:
                _attempt(db, n)
            except Exception:  # noqa: BLE001 - never let one bad row stop the loop
                log.exception("workflow notice %s crashed", n.id)
                n.status = "failed"
            db.commit()
            done += 1
    return done


def _attempt(db, n: WorkflowNotice) -> None:
    u = db.get(User, n.user_id)
    if not u or u.status != UserStatus.ACTIVE:
        n.status = "skipped"
        return
    minutes = settings_store.get(db, "limits").get("retention_minutes", 60)
    subject, body = email.render(db, "workflow_finished", name=n.payload.get("name", "Workflow"),
                                 summary=summary(n.payload), minutes=str(minutes))
    n.attempts += 1
    if email.send(u.email, subject, body):
        n.status, n.sent_at = "sent", datetime.now(timezone.utc)
    elif n.attempts >= MAX_ATTEMPTS:
        n.status = "failed"
    else:
        n.next_attempt_at = datetime.now(timezone.utc) + timedelta(minutes=2 ** n.attempts)
