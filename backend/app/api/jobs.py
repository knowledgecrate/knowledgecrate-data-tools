"""Upload + job lifecycle + secure downloads."""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.db import get_db, get_sessionmaker
from app.deps import Identity, ensure_anon, get_identity, require_user, require_verified
from app.models import FileRole, Job, JobFile, JobState
from app.security import constant_eq, new_token, sanitize_filename, token_hash
from app.services import plans, quota, settings_store, storage, workflows
from app.services.catalogue import visible_tool
from app.services.jobs import is_active, transition
from app.services.options import OptionError, redact, validate_options
from app.services.ratelimit import rate_limit
from app.services.validation import ValidationFailed, validate_file
from app.tools.registry import TOOLS_BY_SLUG

log = logging.getLogger("kc.jobs")
router = APIRouter(prefix="/api/v1", tags=["jobs"])

MAX_JOB_TOTAL_MB = 200


def job_view(job: Job) -> dict:
    tool = TOOLS_BY_SLUG.get(job.tool_slug)
    outputs = [
        {"id": str(f.id), "name": f.original_name, "size": f.size_bytes, "mime": f.mime_type}
        for f in sorted(job.files, key=lambda f: f.position)
        if f.role == FileRole.OUTPUT and f.deleted_at is None
    ]
    if job.tool_slug == "workflow":  # services.workflows.SLUG: name and steps, never step options (may hold passwords)
        name = str(job.options.get("name") or "Workflow")
        names = lambda steps: [{"tool": st.get("tool"), "tool_name": getattr(TOOLS_BY_SLUG.get(st.get("tool")), "name", st.get("tool"))}  # noqa: E731
                               for st in steps]
        opts = {"steps": names(job.options.get("steps", []))}
        if b := job.options.get("branch"):  # the check's kind only: its words may be private
            from app.services.workflows import describe_check

            opts["branch"] = {"check": describe_check(b["check"]),
                              **{k: {"steps": names(b[k]["steps"]), "email": b[k]["email"], "keep": b[k]["keep"]} for k in ("yes", "no")}}
    else:
        name = tool.name if tool else job.tool_slug
        opts = {k: v for k, v in (redact(tool, job.options) if tool else {}).items() if not k.startswith("_")}
    return {
        "id": str(job.id),
        "tool": job.tool_slug,
        "tool_name": name,
        "state": job.state.value,
        "error": job.error_message,
        "progress": job.progress if job.state == JobState.PROCESSING else None,
        "options": opts,
        "created_at": job.created_at.isoformat(),
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "expires_at": job.expires_at.isoformat(),
        "outputs": outputs if job.state == JobState.COMPLETED else [],
        "note": job.result_note if job.state == JobState.COMPLETED else None,
        "input_bytes": sum(f.size_bytes for f in job.files if f.role == FileRole.INPUT),
    }


def authorize(job: Job, ident: Identity, token: str | None) -> None:
    """A job ID alone never grants access: need ownership or the retrieval token."""
    if ident.user and job.user_id == ident.user.id:
        return
    if job.user_id is None and ident.anon and job.anon_session_id == ident.anon.id:
        return
    if token and len(token) <= 200 and constant_eq(token_hash(token), job.retrieval_token_hash):
        return
    raise HTTPException(404, "Job not found.")  # 404, not 403: do not confirm existence


def _get_job(db: Session, job_id: str) -> Job:
    try:
        jid = uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(404, "Job not found.") from None
    job = db.get(Job, jid)
    if not job:
        raise HTTPException(404, "Job not found.")
    return job


class ScanUnavailable(Exception):
    pass


def _alert(title: str, body: str, key: str) -> None:
    """Admin email in the background (no file names or personal data)."""
    import threading

    from app.services.notify import notify_in_new_session

    threading.Thread(target=notify_in_new_session, args=("security", title, body, key), daemon=True).start()


async def _scan_uploads(db: Session, tool_slug: str, files: list[tuple[Path, JobFile]]) -> None:
    """ClamAV every input before the job is accepted. Infected: refused (and deleted by the caller)."""
    from app.api.auth import audit
    from app.models import MalwareScanResult
    from app.services import malware

    cfg = settings_store.get(db, "malware")
    if not cfg.get("scan_uploads", True) or not malware.available():
        return
    results = []
    for path, jf in files:
        r = await run_in_threadpool(malware.scan_file, path)
        if r.verdict == "infected":
            with get_sessionmaker()() as s2:
                audit(s2, "upload.malware_blocked", None, None, tool=tool_slug, signature=r.detail)
                s2.commit()
            _alert("Malware upload blocked", f"An upload to {tool_slug} was refused: {r.detail}.", "malware_blocked")
            raise ValidationFailed(f"{jf.original_name}: our malware scanner flagged this file ({r.detail}). "
                                   "It was deleted and not processed.")
        if r.verdict == "error":
            _alert("Malware scanner unavailable", "An upload could not be scanned: the ClamAV scanner did not answer. "
                   + ("Uploads are being refused until it is back." if cfg.get("block_when_unavailable")
                      else "Uploads are accepted unscanned until it is back (Admin → Settings → malware)."),
                   "malware_scanner_down")
            if cfg.get("block_when_unavailable"):
                raise ScanUnavailable
        results.append((jf, r))
    db.flush()
    for jf, r in results:
        db.add(MalwareScanResult(job_file_id=jf.id, scanner="clamav", verdict=r.verdict, details=r.detail or None))


def _limit(ent: dict, via_api: bool) -> int:
    """Daily job limit for this request: the plan's API allowance for API keys, else the website one."""
    if not via_api:
        return ent["daily_jobs"]
    if ent["api_daily_jobs"] <= 0:
        raise HTTPException(403, "Your plan does not include API access.")
    return ent["api_daily_jobs"]


@router.get("/quota")
def my_quota(ident: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    ent = plans.entitlements(db, ident.user)
    verified = ident.user if ident.user and ident.user.email_verified_at else None
    rem = quota.remaining(db, verified.id if verified else None, ident.anon_id, ident.ip_hash, ent["daily_jobs"])
    api = ({"api_limit": ent["api_daily_jobs"],
            "api_remaining": quota.remaining(db, verified.id, None, ident.ip_hash, ent["api_daily_jobs"], True)}
           if verified else {"api_limit": 0, "api_remaining": 0})
    if ident.api_key:  # an API client sees its own allowance as the main figures
        rem = api["api_remaining"]
    return {"limit": ent["api_daily_jobs"] if ident.api_key else ent["daily_jobs"], "remaining": rem, **api, "max_upload_mb": ent["max_upload_mb"],
            "max_files_per_job": ent["max_files_per_job"], "retention_minutes": ent["retention_minutes"],
            "ocr_max_pages": ent["ocr_max_pages"], "plan": ent["plan"], "plan_name": ent["plan_name"],
            "workflows": workflows.limits(db, ent)}


@router.post("/jobs", status_code=201, dependencies=[Depends(rate_limit("jobs", 20, 3600, api=(60, 60)))])
async def create_job(
    response: Response,
    tool: str = Form(...),
    options: str = Form("{}"),
    files: list[UploadFile] = File(...),
    ident: Identity = Depends(get_identity),
    db: Session = Depends(get_db),
):
    t = visible_tool(db, tool)
    if not t or t.mode != "job" or t.input != "files":
        raise HTTPException(404, "Unknown tool.")
    ent = plans.entitlements(db, ident.user)
    if not (t.min_files <= len(files) <= min(t.max_files, ent["max_files_per_job"])):
        raise HTTPException(400, f"This tool needs between {t.min_files} and {t.max_files} files.")
    try:
        raw_opts = json.loads(options or "{}")
        if not isinstance(raw_opts, dict):
            raise ValueError
        clean_opts = validate_options(t, raw_opts)
    except (ValueError, json.JSONDecodeError):
        raise HTTPException(400, "Invalid options.") from None
    except OptionError as e:
        raise HTTPException(400, str(e)) from None

    if t.processor == "pdf_ocr":
        clean_opts["_ocr_max_pages"] = ent["ocr_max_pages"]  # internal: never shown, not user-settable
    return await accept_upload(db, ident, response, ent, slug=t.slug, extensions=t.extensions, accepts=t.accepts,
                               options=clean_opts, files=files)


async def accept_upload(db: Session, ident: Identity, response: Response, ent: dict, *, slug: str,
                        extensions: tuple[str, ...], accepts: tuple[str, ...], options: dict, files: list[UploadFile],
                        units: int = 1, long: bool = False) -> dict:
    """Store, check (type, malware), count against the quota and queue an upload job. Shared by single
    tools and workflow runs; `units` jobs are counted (a workflow batch counts one per file)."""
    limits = settings_store.get(db, "limits")
    verified_user = ident.user if ident.user and ident.user.email_verified_at else None
    via_api = ident.api_key is not None
    limit = _limit(ent, via_api)
    left = quota.remaining(db, verified_user.id if verified_user else None, ident.anon_id, ident.ip_hash, limit, via_api)
    if left <= 0:
        raise HTTPException(429, f"Daily {'API ' if via_api else ''}limit of {limit} jobs reached. It resets at midnight IST."
                            + ("" if verified_user else " Create a free account for a higher limit."))
    if units > left:
        raise HTTPException(429, f"This run counts as {units} jobs (one per file), but you have {left} left today.")
    in_flight = db.scalar(select(func.count()).select_from(Job).where(Job.state.in_([JobState.QUEUED, JobState.PROCESSING])))
    if in_flight >= limits["max_queue_length"]:
        raise HTTPException(503, "The server is busy. Please try again in a few minutes.")
    try:
        storage.ensure_capacity()
    except storage.StorageFull as e:
        raise HTTPException(503, str(e)) from None

    anon = None if ident.user else ensure_anon(db, ident, response)
    retrieval = new_token()
    job = Job(
        tool_slug=slug,
        user_id=ident.user.id if ident.user else None,
        anon_session_id=anon.id if anon else None,
        retrieval_token_hash=token_hash(retrieval),
        options=options,
        priority=bool(ent["priority"]),
        api_key_id=ident.api_key.id if ident.api_key else None,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=ent["retention_minutes"]),
    )
    db.add(job)
    db.flush()
    transition(db, job, JobState.UPLOADING)
    db.commit()

    max_bytes = ent["max_upload_mb"] * 1024 * 1024
    total = 0
    try:
        stored: list[tuple[Path, JobFile, str]] = []
        for pos, up in enumerate(files):
            name = sanitize_filename(up.filename or f"file{pos + 1}")
            ext = Path(name).suffix.lower()
            if extensions and ext not in extensions:
                raise ValidationFailed(f"{name}: unsupported file type. Allowed: {', '.join(extensions)}")
            path, rel = storage.new_file_path("uploads", job.id)
            size, digest = await storage.save_stream(up, path, max_bytes)
            if size == 0:
                raise ValidationFailed(f"{name} is empty.")
            total += size
            if total > MAX_JOB_TOTAL_MB * 1024 * 1024:
                raise ValidationFailed(f"Total upload exceeds {MAX_JOB_TOTAL_MB} MB.")
            jf = JobFile(job_id=job.id, role=FileRole.INPUT, position=pos, storage_path=rel, original_name=name,
                         mime_type="application/octet-stream", size_bytes=size, sha256=digest)
            stored.append((path, jf, ext))
        transition(db, job, JobState.VALIDATING)
        db.commit()
        for path, jf, ext in stored:
            jf.mime_type = await run_in_threadpool(validate_file, path, ext, accepts)
            db.add(jf)
        await _scan_uploads(db, slug, [(path, jf) for path, jf, _ in stored])
        quota.reserve(db, job.id, verified_user.id if verified_user else None, ident.anon_id, ident.ip_hash, limit, via_api, units)
        transition(db, job, JobState.QUEUED)
        db.commit()
    except (ValidationFailed, storage.TooLarge) as e:
        db.rollback()
        _fail_early(job.id, str(e))
        raise HTTPException(400, str(e)) from None
    except quota.QuotaExceeded as e:
        db.rollback()
        _fail_early(job.id, str(e))
        raise HTTPException(429, str(e)) from None
    except ScanUnavailable:
        db.rollback()
        _fail_early(job.id, "Files can't be checked for malware right now.")
        raise HTTPException(503, "Files can't be checked for malware right now. Please try again in a few minutes.") from None

    from app.worker.dispatch import enqueue

    enqueue(job.id, job.priority, long)
    return {"job": job_view(job), "retrieval_token": retrieval}


class UrlJobIn(BaseModel):
    tool: str = Field(max_length=80)
    url: str = Field(min_length=8, max_length=2000)
    options: dict = Field(default_factory=dict)


@router.post("/jobs/url", status_code=201,
             dependencies=[Depends(rate_limit("jobs", 20, 3600, api=(60, 60))), Depends(rate_limit("webfetch", 10, 3600, api=(10, 3600)))])
async def create_url_job(body: UrlJobIn, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    """Web page to PDF: the API fetches the page (SSRF-guarded, services/webfetch.py) and stores the bundle
    as the job's input; the worker renders it with no network. The URL itself is not stored or logged."""
    from app.services import webfetch

    t = visible_tool(db, body.tool)
    if not t or t.mode != "job" or t.input != "url":
        raise HTTPException(404, "Unknown tool.")
    try:
        clean_opts = validate_options(t, body.options)
    except OptionError as e:
        raise HTTPException(400, str(e)) from None
    limits = settings_store.get(db, "limits")
    ent = plans.entitlements(db, ident.user)
    via_api = ident.api_key is not None
    limit = _limit(ent, via_api)
    if quota.remaining(db, ident.user.id, ident.anon_id, ident.ip_hash, limit, via_api) <= 0:
        raise HTTPException(429, f"Daily {'API ' if via_api else ''}limit of {limit} jobs reached. It resets at midnight IST.")
    in_flight = db.scalar(select(func.count()).select_from(Job).where(Job.state.in_([JobState.QUEUED, JobState.PROCESSING])))
    if in_flight >= limits["max_queue_length"]:
        raise HTTPException(503, "The server is busy. Please try again in a few minutes.")
    try:
        storage.ensure_capacity()
    except storage.StorageFull as e:
        raise HTTPException(503, str(e)) from None
    try:
        bundle, info = await run_in_threadpool(webfetch.fetch_bundle, body.url)
    except webfetch.FetchError as e:
        raise HTTPException(400, str(e)) from None
    except Exception:  # noqa: BLE001 - never echo internals for a remote fetch
        log.warning("web fetch failed unexpectedly", exc_info=False)
        raise HTTPException(400, "The page could not be fetched.") from None

    retrieval = new_token()
    job = Job(tool_slug=t.slug, user_id=ident.user.id, retrieval_token_hash=token_hash(retrieval),
              options=clean_opts, priority=bool(ent["priority"]), api_key_id=ident.api_key.id if ident.api_key else None,
              expires_at=datetime.now(timezone.utc) + timedelta(minutes=ent["retention_minutes"]))
    db.add(job)
    db.flush()
    transition(db, job, JobState.UPLOADING)
    db.commit()
    try:
        path, rel = storage.new_file_path("uploads", job.id)
        path.write_bytes(bundle)
        transition(db, job, JobState.VALIDATING)
        jf = JobFile(job_id=job.id, role=FileRole.INPUT, position=0, storage_path=rel,
                     original_name=sanitize_filename(f"{info['host']}.zip"), mime_type="application/zip",
                     size_bytes=len(bundle), sha256=hashlib.sha256(bundle).hexdigest())
        jf.mime_type = await run_in_threadpool(validate_file, path, ".zip", t.accepts)
        db.add(jf)
        await _scan_uploads(db, t.slug, [(path, jf)])
        quota.reserve(db, job.id, ident.user.id, ident.anon_id, ident.ip_hash, limit, via_api)
        transition(db, job, JobState.QUEUED)
        db.commit()
    except ValidationFailed as e:
        db.rollback()
        _fail_early(job.id, str(e))
        raise HTTPException(400, str(e)) from None
    except quota.QuotaExceeded as e:
        db.rollback()
        _fail_early(job.id, str(e))
        raise HTTPException(429, str(e)) from None
    except ScanUnavailable:
        db.rollback()
        _fail_early(job.id, "Files can't be checked for malware right now.")
        raise HTTPException(503, "Files can't be checked for malware right now. Please try again in a few minutes.") from None

    from app.worker.dispatch import enqueue

    enqueue(job.id, job.priority)
    return {"job": job_view(job), "retrieval_token": retrieval,
            "fetched": {"resources": info["resources"], "skipped": info["skipped"]}}


def _fail_early(job_id: uuid.UUID, msg: str) -> None:
    with get_sessionmaker()() as db:
        job = db.get(Job, job_id)
        if job and is_active(job):
            job.error_message = msg[:500]
            job.error_code = "validation"
            transition(db, job, JobState.FAILED, msg)
            db.commit()
    storage.remove_job_dirs(job_id)


@router.get("/jobs/{job_id}")
def get_job(job_id: str, ident: Identity = Depends(get_identity), db: Session = Depends(get_db),
            x_retrieval_token: str | None = Header(None)):
    job = _get_job(db, job_id)
    authorize(job, ident, x_retrieval_token)
    return job_view(job)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, ident: Identity = Depends(get_identity), db: Session = Depends(get_db),
               x_retrieval_token: str | None = Header(None)):
    job = db.execute(select(Job).where(Job.id == _get_job(db, job_id).id).with_for_update()).scalar_one()
    authorize(job, ident, x_retrieval_token)
    if job.state in (JobState.CREATED, JobState.UPLOADING, JobState.VALIDATING, JobState.QUEUED, JobState.PROCESSING):
        transition(db, job, JobState.CANCELLED, "cancelled by user")
        quota.release(db, job.id, job.user_id, job.anon_session_id, None)
        db.commit()
    return job_view(job)


@router.delete("/jobs/{job_id}", status_code=204)
def delete_job_files(job_id: str, ident: Identity = Depends(get_identity), db: Session = Depends(get_db),
                     x_retrieval_token: str | None = Header(None)):
    """User-initiated immediate deletion (right to erasure) of a finished job's files."""
    job = _get_job(db, job_id)
    authorize(job, ident, x_retrieval_token)
    if is_active(job):
        raise HTTPException(409, "Cancel the job before deleting it.")
    now = datetime.now(timezone.utc)
    db.execute(update(JobFile).where(JobFile.job_id == job.id).values(deleted_at=now, lease_until=None))
    if job.state != JobState.EXPIRED:
        transition(db, job, JobState.EXPIRED, "deleted by user")
    db.commit()
    storage.remove_job_dirs(job.id)
    return Response(status_code=204)


def _release_lease(file_id: uuid.UUID) -> None:
    with get_sessionmaker()() as db:
        db.execute(update(JobFile).where(JobFile.id == file_id).values(lease_until=None))
        db.commit()


@router.get("/jobs/{job_id}/files/{file_id}")
def download(job_id: str, file_id: str, request: Request, t: str | None = Query(None, max_length=200),
             ident: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    job = _get_job(db, job_id)
    authorize(job, ident, t or request.headers.get("x-retrieval-token"))
    if job.state != JobState.COMPLETED or job.expires_at < datetime.now(timezone.utc):
        raise HTTPException(410, "This result has expired. Please process the file again.")
    try:
        fid = uuid.UUID(file_id)
    except ValueError:
        raise HTTPException(404, "File not found.") from None
    jf = next((f for f in job.files if f.id == fid and f.role == FileRole.OUTPUT and f.deleted_at is None), None)
    if not jf:
        raise HTTPException(404, "File not found.")
    path = storage.resolve(jf.storage_path)
    if not path.is_file():
        raise HTTPException(410, "This result has expired.")
    # lease: cleanup will not delete this file while it is being downloaded
    jf.lease_until = storage.lease_until(10)
    db.commit()
    return FileResponse(
        path, media_type=jf.mime_type, filename=jf.original_name,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"},
        background=BackgroundTask(_release_lease, jf.id),
    )


@router.get("/me/jobs")
def my_jobs(ident: Identity = Depends(require_user), db: Session = Depends(get_db), limit: int = Query(50, le=200)):
    rows = db.execute(select(Job).where(Job.user_id == ident.user.id).order_by(Job.created_at.desc()).limit(limit)).scalars()
    return [job_view(j) for j in rows]
