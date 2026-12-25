"""Public catalogue, site config, consent records, privacy requests, XSD validation, health."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import Identity, get_identity
from app.models import FAQ, Announcement, ConsentRecord, ContentPage, DataRequest, Plan, SEOMetadata
from app.services import seo, settings_store, storage
from app.services.catalogue import public_catalogue, visible_tool
from app.services.ratelimit import get_redis, rate_limit
from app.services.xmlsafe import XMLError, validate_xsd

router = APIRouter(prefix="/api/v1", tags=["public"])


@router.get("/catalogue")
def catalogue(db: Session = Depends(get_db)):
    return settings_store.cached("public:catalogue", lambda: public_catalogue(db))


@router.get("/tools/{slug}")
def tool(slug: str, db: Session = Depends(get_db)):
    t = visible_tool(db, slug)
    if not t:
        raise HTTPException(404, "Tool not found.")
    faqs = db.execute(select(FAQ).where(FAQ.scope == slug, FAQ.published).order_by(FAQ.sort_order)).scalars().all()
    d = t.public()
    d["faqs"] += [{"q": f.question, "a": f.answer} for f in faqs]
    return d


@router.get("/site")
def site(db: Session = Depends(get_db)):
    """Public, non-secret site configuration used by the SPA (branding, analytics IDs, privacy)."""
    return settings_store.cached("public:site", lambda: _site(db))


def _site(db: Session) -> dict:
    now = datetime.now(timezone.utc)
    a = settings_store.get(db, "analytics")
    p = settings_store.get(db, "privacy")
    anns = db.execute(select(Announcement).where(
        Announcement.active,
        or_(Announcement.starts_at.is_(None), Announcement.starts_at <= now),
        or_(Announcement.ends_at.is_(None), Announcement.ends_at >= now))).scalars().all()
    faqs = db.execute(select(FAQ).where(FAQ.scope == "home", FAQ.published).order_by(FAQ.sort_order)).scalars().all()
    reg = settings_store.get(db, "registration")
    pro = db.execute(select(Plan).where(Plan.slug == "pro")).scalar_one_or_none()
    return {
        "branding": settings_store.get(db, "branding"),
        "limits": {k: v for k, v in settings_store.get(db, "limits").items() if k in ("max_upload_mb", "retention_minutes", "anon_daily_jobs", "user_daily_jobs")}
                  | {"pro_retention_minutes": int(pro.limits["retention_minutes"]) if pro and pro.limits.get("retention_minutes") else None},
        "analytics": {
            "umami": {"enabled": a["umami_enabled"], "script_url": a["umami_script_url"], "website_id": a["umami_website_id"]},
            "ga4": {"enabled": a["ga4_enabled"], "measurement_id": a["ga4_measurement_id"]},
            **({"custom": {"url": a["custom_script_url"]}} if a["custom_script_enabled"] and a["custom_script_url"] else {}),
        },
        "privacy": {"policy_version": p["policy_version"], "honor_gpc": p["honor_gpc"],
                    "grievance_email": p["grievance_email"], "grievance_officer_name": p["grievance_officer_name"],
                    "legal_name": p["legal_name"], "postal_address": p["postal_address"]},
        "registration": {"enabled": reg["enabled"], "magic_links_enabled": reg["magic_links_enabled"]},
        "plans": {"pricing_page_enabled": bool(settings_store.get(db, "plans").get("pricing_page_enabled"))},
        "announcements": [{"id": x.id, "message": x.message, "level": x.level} for x in anns],
        "faqs": [{"q": f.question, "a": f.answer} for f in faqs],
        "seo": {m.path: {"title": m.title, "description": m.description, "noindex": m.noindex}
                for m in db.execute(select(SEOMetadata).limit(1000)).scalars()},
    }


@router.get("/seo/head")
def seo_head(path: str, db: Session = Depends(get_db)):
    """The <head> tags of a page that differs from its built-in text (204 if it doesn't). nginx puts them in the HTML."""
    html = seo.head(db, path)
    return Response(html, media_type="text/html") if html else Response(status_code=204)


@router.get("/seo/sitemap.xml")
def seo_sitemap(db: Session = Depends(get_db)):
    return Response(seo.sitemap(db), media_type="application/xml")


@router.get("/pages/{slug}")
def page(slug: str, db: Session = Depends(get_db)):
    p = db.get(ContentPage, slug)
    if not p or not p.published:
        raise HTTPException(404, "Page not found.")
    return {"slug": p.slug, "title": p.title, "body_markdown": p.body_markdown, "version": p.version,
            "updated_at": p.updated_at.isoformat()}


class ConsentIn(BaseModel):
    consent_id: uuid.UUID
    policy_version: str = Field(max_length=20)
    choices: dict[str, bool]
    source: str = Field(pattern=r"^(banner|settings|gpc)$")


@router.post("/consent", status_code=201, dependencies=[Depends(rate_limit("consent", 30, 3600))])
def record_consent(body: ConsentIn, ident: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    """Store proof of consent (who = random consent id, what, when, which policy version). No IP stored."""
    allowed = {"necessary", "analytics", "marketing"}
    if set(body.choices) - allowed:
        raise HTTPException(400, "Unknown consent category.")
    choices = {k: bool(body.choices.get(k, False)) for k in allowed} | {"necessary": True}
    db.add(ConsentRecord(consent_id=body.consent_id, user_id=ident.user_id, policy_version=body.policy_version,
                         choices=choices, source=body.source))
    db.commit()
    return {"ok": True}


class PrivacyRequestIn(BaseModel):
    kind: str = Field(pattern=r"^(access|erasure|correction|grievance|optout|nominate)$")
    email: EmailStr
    details: str = Field(max_length=4000)


@router.post("/privacy-requests", status_code=201, dependencies=[Depends(rate_limit("privacy-req", 5, 3600))])
def privacy_request(body: PrivacyRequestIn, bg: BackgroundTasks, ident: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    """Data-principal / data-subject / consumer rights and grievance intake (DPDPA s.11-14, GDPR ch. III, CCPA)."""
    from app.services.notify import notify_in_new_session

    dr = DataRequest(user_id=ident.user_id, kind=body.kind, details=f"contact: {body.email}\n\n{body.details}")
    db.add(dr)
    db.commit()
    # no requester details in the email: admins read them in the admin area
    bg.add_task(notify_in_new_session, "privacy_request", f"New privacy request ({body.kind})",
                f"A new '{body.kind}' request was submitted (reference {str(dr.id)[:8]}). Respond within 30 days: Admin → Privacy requests.")
    return {"id": str(dr.id), "message": "Request received. We will verify your identity and respond within 30 days."}


class XSDIn(BaseModel):
    xml: str = Field(max_length=2_000_000)
    xsd: str = Field(max_length=1_000_000)


@router.post("/xml/xsd-validate", dependencies=[Depends(rate_limit("xsd", 60, 600))])
async def xsd_validate(body: XSDIn, db: Session = Depends(get_db)):
    if not visible_tool(db, "xsd-validator"):
        raise HTTPException(404, "Tool not found.")
    try:
        errors = await run_in_threadpool(validate_xsd, body.xml, body.xsd)
    except XMLError as e:
        raise HTTPException(400, str(e)) from None
    return {"valid": not errors, "errors": errors}


@router.get("/fx")
def fx_rates(db: Session = Depends(get_db)):
    """Currency converter: ECB reference rates (per 1 EUR). Fetched in the background; one try if empty."""
    from app.services import fx

    data = fx.current(db)
    if not data["rates"]:
        fx.refresh_if_stale(db)
        data = fx.current(db)
    if not data["rates"]:
        raise HTTPException(503, "Exchange rates are not available right now. Please try again later.")
    return data


@router.get("/health/live")
def live():
    return {"status": "ok"}


@router.get("/health/ready")
def ready(db: Session = Depends(get_db)):
    checks = {}
    try:
        db.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception:  # noqa: BLE001
        checks["postgres"] = "down"
    try:
        get_redis().ping()
        checks["redis"] = "ok"
    except Exception:  # noqa: BLE001
        checks["redis"] = "down"
    try:
        checks["disk_free_mb"] = storage.free_mb()
    except Exception:  # noqa: BLE001
        checks["disk_free_mb"] = None
    ok = checks["postgres"] == "ok" and checks["redis"] == "ok"
    if not ok:
        raise HTTPException(503, detail=checks)
    return {"status": "ok", **checks}
