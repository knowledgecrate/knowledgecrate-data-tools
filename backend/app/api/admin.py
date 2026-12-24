"""Admin API. Every endpoint enforces a permission server-side and audits changes."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import Identity, admin_ip_guard, require_permission, require_super_admin
from app.models import (
    FAQ,
    AdminRole,
    Announcement,
    AuditLog,
    ConsentRecord,
    ContentPage,
    DataRequest,
    Job,
    JobState,
    Tool,
    ToolCategory,
    User,
    UserSession,
    UserStatus,
)
from app.api.auth import audit
from app.api.jobs import job_view
from app.services import settings_store, storage
from app.services.catalogue import public_catalogue
from app.services.ratelimit import get_redis
from app.worker.dispatch import queue_length

router = APIRouter(prefix="/api/v1/admin", tags=["admin"], dependencies=[Depends(admin_ip_guard)])


def now():
    return datetime.now(timezone.utc)


@router.get("/overview")
def overview(ident: Identity = Depends(require_permission("dashboard.view")), db: Session = Depends(get_db)):
    day = now() - timedelta(days=1)
    by_state = dict(db.execute(select(Job.state, func.count()).group_by(Job.state)).all())
    by_tool = db.execute(select(Job.tool_slug, func.count()).where(Job.created_at > day).group_by(Job.tool_slug)
                         .order_by(func.count().desc()).limit(10)).all()
    redis_ok, queue_len = True, None
    try:
        queue_len = queue_length(get_redis())
    except Exception:  # noqa: BLE001
        redis_ok = False
    return {
        "jobs_by_state": {k.value: v for k, v in by_state.items()},
        "jobs_24h": db.scalar(select(func.count()).select_from(Job).where(Job.created_at > day)),
        "failed_24h": db.scalar(select(func.count()).select_from(Job).where(Job.created_at > day, Job.state == JobState.FAILED)),
        "top_tools_24h": [{"tool": t, "count": c} for t, c in by_tool],
        "users_total": db.scalar(select(func.count()).select_from(User)),
        "users_verified": db.scalar(select(func.count()).select_from(User).where(User.status == UserStatus.ACTIVE)),
        "open_privacy_requests": db.scalar(select(func.count()).select_from(DataRequest).where(DataRequest.status == "open")),
        "storage": {"free_mb": storage.free_mb(), "used_mb": storage.used_mb()},
        "redis": {"ok": redis_ok, "queue_length": queue_len},
        "postgres": {"ok": True, "size_mb": db.scalar(text("SELECT pg_database_size(current_database())/1048576"))},
    }


@router.get("/jobs")
def jobs(state: JobState | None = None, limit: int = Query(100, le=500),
         ident: Identity = Depends(require_permission("jobs.view")), db: Session = Depends(get_db)):
    q = select(Job).order_by(Job.created_at.desc()).limit(limit)
    if state:
        q = q.where(Job.state == state)
    return [job_view(j) | {"user_id": str(j.user_id) if j.user_id else None, "attempts": j.attempts}
            for j in db.execute(q).scalars()]


@router.post("/jobs/{job_id}/cancel")
def admin_cancel(job_id: uuid.UUID, request: Request, ident: Identity = Depends(require_permission("jobs.manage")),
                 db: Session = Depends(get_db)):
    from app.services.jobs import is_active, transition

    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404)
    if is_active(job):
        transition(db, job, JobState.CANCELLED, "cancelled by admin")
        audit(db, "admin.job_cancel", request, ident.user_id, job=str(job_id))
        db.commit()
    return job_view(job)


@router.get("/users")
def users(q: str | None = None, limit: int = Query(100, le=500),
          ident: Identity = Depends(require_permission("users.view")), db: Session = Depends(get_db)):
    stmt = select(User).order_by(User.created_at.desc()).limit(limit)
    if q:
        stmt = stmt.where(User.email_normalized.contains(q.lower()))
    return [{"id": str(u.id), "email": u.email, "status": u.status.value, "verified": bool(u.email_verified_at),
             "roles": [r.name for r in u.roles], "is_super_admin": u.is_super_admin, "mfa_enabled": u.mfa_enabled_at is not None,
             "created_at": u.created_at.isoformat(), "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None}
            for u in db.execute(stmt).scalars()]


class UserPatch(BaseModel):
    status: UserStatus | None = None
    roles: list[str] | None = None


@router.patch("/users/{user_id}")
def patch_user(user_id: uuid.UUID, body: UserPatch, request: Request, bg: BackgroundTasks,
               ident: Identity = Depends(require_permission("users.manage")), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404)
    if u.is_super_admin and not ident.user.is_super_admin:
        raise HTTPException(403, "Only a super admin can modify a super admin.")
    if body.status:
        u.status = body.status
        if body.status == UserStatus.DISABLED:
            db.execute(update(UserSession).where(UserSession.user_id == u.id).values(revoked_at=now()))
    if body.roles is not None:
        if not ident.user.is_super_admin:
            raise HTTPException(403, "Only a super admin can change roles.")
        new_roles = list(db.execute(select(AdminRole).where(AdminRole.name.in_(body.roles))).scalars())
        if len(new_roles) != len(set(body.roles)):
            raise HTTPException(400, "Unknown role.")
        before = sorted(r.name for r in u.roles)
        u.roles = new_roles
        if before != sorted(body.roles):
            from app.services.notify import notify_in_new_session

            bg.add_task(notify_in_new_session, "security", "Admin roles changed",
                        f"A super admin changed an account's admin roles from {', '.join(before) or 'none'} to "
                        f"{', '.join(sorted(body.roles)) or 'none'}. See the audit log for details.")
            # roles changed: the account's other sessions must sign in again
            db.execute(update(UserSession).where(UserSession.user_id == u.id).values(revoked_at=now()))
    audit(db, "admin.user_update", request, ident.user_id, target=str(user_id), status=body.status and body.status.value, roles=body.roles)
    db.commit()
    return {"ok": True}


@router.get("/tools")
def admin_tools(ident: Identity = Depends(require_permission("catalogue.manage")), db: Session = Depends(get_db)):
    return public_catalogue(db, include_hidden=True)


class ToolPatch(BaseModel):
    visible: bool | None = None
    popular: bool | None = None
    sort_order: int | None = Field(None, ge=0, le=100000)
    name: str | None = Field(None, min_length=2, max_length=120)
    short_description: str | None = Field(None, min_length=5, max_length=300)


@router.patch("/tools/{slug}")
def patch_tool(slug: str, body: ToolPatch, request: Request,
               ident: Identity = Depends(require_permission("catalogue.manage")), db: Session = Depends(get_db)):
    t = db.get(Tool, slug)
    if not t:
        raise HTTPException(404)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(t, k, v)
    audit(db, "admin.tool_update", request, ident.user_id, tool=slug, **changes)
    db.commit()
    return {"ok": True}


class CategoryPatch(BaseModel):
    visible: bool | None = None
    sort_order: int | None = Field(None, ge=0, le=100000)


@router.patch("/categories/{slug}")
def patch_category(slug: str, body: CategoryPatch, request: Request,
                   ident: Identity = Depends(require_permission("catalogue.manage")), db: Session = Depends(get_db)):
    c = db.get(ToolCategory, slug)
    if not c:
        raise HTTPException(404)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(c, k, v)
    audit(db, "admin.category_update", request, ident.user_id, category=slug, **body.model_dump(exclude_none=True))
    db.commit()
    return {"ok": True}


SETTING_PERMS = {"limits": "settings.manage", "branding": "content.manage", "registration": "settings.manage",
                 "privacy": "settings.manage", "analytics": "analytics.manage", "notifications": "email.manage",
                 "security": "security.manage", "plans": "plans.manage", "tax": "plans.manage",
                 "api": "settings.manage", "malware": "security.manage",
                 "workflows": "settings.manage", "mail": "settings.manage"}


MAIL_INT_LIMITS = {"check_minutes": (1, 1440), "max_rules": (0, 100), "max_message_mb": (1, 50), "max_per_check": (1, 100),
                   "attach_max_mb": (0, 20)}


def _check_mail(body: dict) -> None:
    for k, v in body.items():
        if k in ("enabled", "free", "paid"):
            if not isinstance(v, bool):
                raise HTTPException(400, f"{k} must be true or false.")
        elif k in MAIL_INT_LIMITS:
            lo, hi = MAIL_INT_LIMITS[k]
            if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
                raise HTTPException(400, f"{k} must be a whole number from {lo} to {hi}.")


@router.get("/settings/{key}")
def get_setting(key: str, ident: Identity = Depends(require_permission("settings.view")), db: Session = Depends(get_db)):
    if key not in SETTING_PERMS:
        raise HTTPException(404)
    return settings_store.get(db, key)


@router.put("/settings/{key}")
def put_setting(key: str, body: dict, request: Request, bg: BackgroundTasks,
                ident: Identity = Depends(require_permission("settings.view")), db: Session = Depends(get_db)):
    from app.deps import user_permissions

    perm = SETTING_PERMS.get(key)
    if not perm:
        raise HTTPException(404)
    perms = user_permissions(ident.user)
    if "*" not in perms and perm not in perms:
        raise HTTPException(403, "You do not have permission for this setting.")
    if key == "analytics":
        if {"custom_script_enabled", "custom_script_url"} & set(body):
            if not ident.user.is_super_admin:
                raise HTTPException(403, "Only a super admin may change custom tracking code.")
            if request.headers.get("x-confirm") != "custom-tracking-script":
                raise HTTPException(428, "Explicit confirmation required for custom tracking code.")
            curl = body.get("custom_script_url") or ""
            if curl and (not curl.startswith("https://") or any(c in curl for c in "\"'<> ")):
                raise HTTPException(400, "Custom script must be a plain https:// URL. Inline code is not allowed.")
        mid = body.get("ga4_measurement_id")
        if mid and not _valid_ga4(mid):
            raise HTTPException(400, "GA4 Measurement IDs look like G-XXXXXXXXXX.")
        url = body.get("umami_script_url")
        if url and not (url.startswith("/") or url.startswith("https://")):
            raise HTTPException(400, "Umami script URL must be a site path or https URL.")
    if key == "branding" and "theme" in body and body["theme"] not in settings_store.THEMES:
        raise HTTPException(400, f"Theme must be one of: {', '.join(settings_store.THEMES)}.")
    if key == "notifications":
        _check_notifications(body)
    if key == "privacy":
        _check_privacy(body)
    if key == "security" and body.get("admin_ip_allowlist"):
        from app.security import client_ip, ip_hash
        from app.services import iprules

        ip = client_ip(request)
        iprules.invalidate()
        if iprules.decide(db, ip, ip_hash(ip)) != "allow":
            raise HTTPException(400, "Add an allow rule that covers your own connection first, or you would lock yourself out.")
    if key == "plans":
        if set(body) - {"pricing_page_enabled", "request_instructions"}:
            raise HTTPException(400, "Unknown plan setting.")
        if "pricing_page_enabled" in body and not isinstance(body["pricing_page_enabled"], bool):
            raise HTTPException(400, "pricing_page_enabled must be true or false.")
        if len(str(body.get("request_instructions", ""))) > 1000:
            raise HTTPException(400, "Instructions must be at most 1000 characters.")
    if key == "limits":
        for k, v in body.items():
            if not isinstance(v, int) or v < 0 or v > 100000:
                raise HTTPException(400, f"{k} must be a non-negative integer.")
        if body.get("max_upload_mb", 0) > 200:
            raise HTTPException(400, "max_upload_mb cannot exceed 200 on this server.")
        if body.get("ocr_max_pages", 1) > 500 or body.get("ocr_max_pages", 1) < 1:
            raise HTTPException(400, "ocr_max_pages must be between 1 and 500.")
    if key == "mail":
        _check_mail(body)
    if key == "tax":
        from app.services import gst

        try:
            body = gst.check(body, settings_store.get(db, "tax"))
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
    try:
        val = settings_store.put(db, key, body, ident.user_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    audit(db, "admin.settings_update", request, ident.user_id, key=key, fields=sorted(body))
    db.commit()
    if key == "security":
        from app.services.notify import notify_in_new_session

        state = "turned on" if val.get("admin_ip_allowlist") else "turned off"
        bg.add_task(notify_in_new_session, "security", f"Admin IP allow list {state}",
                    f"The admin area IP allow list was {state}.")
    return val


def _check_privacy(body: dict) -> None:
    from app.services import email

    for k, most in (("legal_name", 200), ("postal_address", 500), ("grievance_officer_name", 200), ("grievance_email", 320), ("policy_version", 40)):
        if k in body:
            if not isinstance(body[k], str) or len(body[k]) > most:
                raise HTTPException(400, f"{k} must be text of at most {most} characters.")
            body[k] = body[k].strip()
    if "grievance_email" in body and not email.valid_address(body["grievance_email"]):
        raise HTTPException(400, "Enter a valid grievance email address.")
    if body.get("policy_version") == "":
        raise HTTPException(400, "policy_version can't be empty.")


def _check_notifications(body: dict) -> None:
    from app.services import email

    if "recipients" in body:
        rs = [r.strip() for r in str(body["recipients"]).split(",") if r.strip()]
        if len(rs) > 10 or not all(email.valid_address(r) for r in rs):
            raise HTTPException(400, "Recipients must be up to 10 email addresses separated by commas.")
        body["recipients"] = ", ".join(rs)
    for k in ("job_failures_per_hour", "failed_logins_per_hour", "disk_free_below_mb", "queue_length_above", "cooldown_minutes"):
        if k in body and (not isinstance(body[k], int) or isinstance(body[k], bool) or not 0 <= body[k] <= 1_000_000):
            raise HTTPException(400, f"{k} must be a whole number of 0 or more.")
    if "cooldown_minutes" in body and body["cooldown_minutes"] < 5:
        raise HTTPException(400, "cooldown_minutes must be at least 5.")


def _valid_ga4(mid: str) -> bool:
    import re
    return bool(re.fullmatch(r"G-[A-Z0-9]{4,16}", mid))


@router.get("/audit")
def audit_log(limit: int = Query(200, le=1000), action: str | None = None,
              ident: Identity = Depends(require_permission("audit.view")), db: Session = Depends(get_db)):
    q = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if action:
        q = q.where(AuditLog.action == action)
    return [{"id": a.id, "action": a.action, "actor": str(a.actor_user_id) if a.actor_user_id else None,
             "details": a.details, "at": a.created_at.isoformat()} for a in db.execute(q).scalars()]


@router.get("/privacy-requests")
def privacy_requests(ident: Identity = Depends(require_permission("privacy.manage")), db: Session = Depends(get_db)):
    return [{"id": str(r.id), "kind": r.kind, "status": r.status, "details": r.details,
             "created_at": r.created_at.isoformat(), "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None}
            for r in db.execute(select(DataRequest).order_by(DataRequest.created_at.desc()).limit(500)).scalars()]


class ResolveIn(BaseModel):
    status: str = Field(pattern=r"^(open|in_progress|completed|rejected)$")


@router.patch("/privacy-requests/{rid}")
def resolve_privacy_request(rid: uuid.UUID, body: ResolveIn, request: Request,
                            ident: Identity = Depends(require_permission("privacy.manage")), db: Session = Depends(get_db)):
    r = db.get(DataRequest, rid)
    if not r:
        raise HTTPException(404)
    r.status = body.status
    r.resolved_at = now() if body.status in ("completed", "rejected") else None
    audit(db, "admin.privacy_request", request, ident.user_id, request_id=str(rid), status=body.status)
    db.commit()
    return {"ok": True}


@router.get("/consent-stats")
def consent_stats(ident: Identity = Depends(require_permission("analytics.manage")), db: Session = Depends(get_db)):
    since = now() - timedelta(days=30)
    rows = db.execute(select(ConsentRecord.choices["analytics"].astext, func.count())
                      .where(ConsentRecord.created_at > since).group_by(ConsentRecord.choices["analytics"].astext)).all()
    return {"last_30_days": {str(k): v for k, v in rows}}


# ---- content: pages, FAQs, announcements
class PageIn(BaseModel):
    title: str = Field(max_length=200)
    body_markdown: str = Field(max_length=200_000)
    version: str = Field("1.0", max_length=20)
    published: bool = True


@router.put("/pages/{slug}")
def put_page(slug: str, body: PageIn, request: Request, ident: Identity = Depends(require_permission("content.manage")),
             db: Session = Depends(get_db)):
    import re
    if not re.fullmatch(r"[a-z0-9-]{2,80}", slug):
        raise HTTPException(400, "Invalid slug.")
    p = db.get(ContentPage, slug) or ContentPage(slug=slug)
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    db.add(p)
    audit(db, "admin.page_update", request, ident.user_id, page=slug, version=body.version)
    db.commit()
    return {"ok": True}


class FAQIn(BaseModel):
    scope: str = Field("home", max_length=80)
    question: str = Field(max_length=300)
    answer: str = Field(max_length=5000)
    sort_order: int = 0
    published: bool = True


@router.get("/faqs")
def list_faqs(ident: Identity = Depends(require_permission("content.manage")), db: Session = Depends(get_db)):
    return [{"id": f.id, "scope": f.scope, "question": f.question, "answer": f.answer, "sort_order": f.sort_order,
             "published": f.published} for f in db.execute(select(FAQ).order_by(FAQ.scope, FAQ.sort_order)).scalars()]


@router.post("/faqs", status_code=201)
def add_faq(body: FAQIn, request: Request, ident: Identity = Depends(require_permission("content.manage")), db: Session = Depends(get_db)):
    f = FAQ(**body.model_dump())
    db.add(f)
    audit(db, "admin.faq_create", request, ident.user_id, scope=body.scope)
    db.commit()
    return {"id": f.id}


@router.delete("/faqs/{fid}", status_code=204)
def del_faq(fid: int, request: Request, ident: Identity = Depends(require_permission("content.manage")), db: Session = Depends(get_db)):
    f = db.get(FAQ, fid)
    if f:
        db.delete(f)
        audit(db, "admin.faq_delete", request, ident.user_id, faq=fid)
        db.commit()


class AnnouncementIn(BaseModel):
    message: str = Field(max_length=500)
    level: str = Field("info", pattern=r"^(info|warning|success)$")
    active: bool = True
    starts_at: datetime | None = None
    ends_at: datetime | None = None


@router.get("/announcements")
def list_ann(ident: Identity = Depends(require_permission("content.manage")), db: Session = Depends(get_db)):
    return [{"id": a.id, "message": a.message, "level": a.level, "active": a.active} for a in db.execute(select(Announcement)).scalars()]


@router.post("/announcements", status_code=201)
def add_ann(body: AnnouncementIn, request: Request, ident: Identity = Depends(require_permission("content.manage")), db: Session = Depends(get_db)):
    a = Announcement(**body.model_dump())
    db.add(a)
    audit(db, "admin.announcement_create", request, ident.user_id)
    db.commit()
    return {"id": a.id}


@router.delete("/announcements/{aid}", status_code=204)
def del_ann(aid: int, request: Request, ident: Identity = Depends(require_permission("content.manage")), db: Session = Depends(get_db)):
    a = db.get(Announcement, aid)
    if a:
        db.delete(a)
        audit(db, "admin.announcement_delete", request, ident.user_id, announcement=aid)
        db.commit()


@router.post("/cleanup/run")
def run_cleanup(request: Request, ident: Identity = Depends(require_super_admin), db: Session = Depends(get_db)):
    from app.worker.celery_app import celery

    celery.send_task("kc.cleanup")
    audit(db, "admin.cleanup_run", request, ident.user_id)
    db.commit()
    return {"queued": True}
