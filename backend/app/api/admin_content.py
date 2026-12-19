"""Admin: SMTP settings, email templates, notification tests, SEO metadata."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import audit
from app.config import get_settings
from app.db import get_db
from app.deps import Identity, admin_ip_guard, require_permission, require_super_admin
from app.models import EmailTemplate, SEOMetadata
from app.services import crypto, settings_store
from app.services import email as mail

router = APIRouter(prefix="/api/v1/admin", tags=["admin"], dependencies=[Depends(admin_ip_guard)])


# ------------------------------------------------------------------ SMTP
def smtp_view(db: Session) -> dict:
    cfg = settings_store.get(db, "smtp")
    s = get_settings()
    source = "admin" if cfg["host"] else ("env" if s.smtp_enabled else "none")
    return {"host": cfg["host"], "port": cfg["port"], "username": cfg["username"], "security": cfg["security"],
            "mail_from": cfg["mail_from"], "password_set": bool(cfg["password_enc"]), "source": source,
            "env_host": s.smtp_host if source == "env" else None}


@router.get("/email/smtp")
def get_smtp(ident: Identity = Depends(require_permission("email.manage")), db: Session = Depends(get_db)):
    return smtp_view(db)


class SMTPIn(BaseModel):
    host: str = Field("", max_length=253)
    port: int = Field(587, ge=1, le=65535)
    username: str = Field("", max_length=200)
    password: str | None = Field(None, max_length=500)  # None = keep the stored one, "" = remove it
    security: str = Field("starttls", pattern=r"^(starttls|ssl|none)$")
    mail_from: str = Field("", max_length=200)


@router.put("/email/smtp")
def put_smtp(body: SMTPIn, request: Request, ident: Identity = Depends(require_super_admin), db: Session = Depends(get_db)):
    """Super admin only: the server connects to whatever host is entered here."""
    host = body.host.strip()
    if host and not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host):
        raise HTTPException(400, "Enter a host name such as smtp.example.com.")
    if body.mail_from and not mail.valid_address(body.mail_from):
        raise HTTPException(400, "From address must look like: KnowledgeCrate <no-reply@example.com>")
    if host and body.security == "none" and body.username:
        raise HTTPException(400, "Use STARTTLS or SSL when sending a password.")
    value = {"host": host, "port": body.port, "username": body.username.strip(), "security": body.security,
             "mail_from": body.mail_from.strip()}
    if body.password is not None:
        value["password_enc"] = crypto.encrypt(body.password, "smtp-password") if body.password else ""
    settings_store.put(db, "smtp", value, ident.user_id)
    audit(db, "admin.smtp_update", request, ident.user_id, host=host, port=body.port, security=body.security,
          password_changed=body.password is not None)
    db.commit()
    return smtp_view(db)


@router.post("/email/test")
def send_test(request: Request, ident: Identity = Depends(require_permission("email.manage")), db: Session = Depends(get_db)):
    """Send a test message to the signed-in admin's own address and report the real SMTP result."""
    import smtplib

    cfg = mail.smtp_config(db)
    if cfg is None:
        raise HTTPException(400, "Email is not configured yet. Enter SMTP settings first.")
    subj, txt = mail.render(db, "test_email")
    try:
        mail.deliver(cfg, ident.user.email, subj, txt)
        ok, detail = True, f"Sent to {ident.user.email}."
    except smtplib.SMTPAuthenticationError:
        ok, detail = False, "The SMTP server rejected the username or password."
    except (smtplib.SMTPException, OSError) as e:
        ok, detail = False, f"Sending failed: {type(e).__name__}. Check host, port and security mode."
    audit(db, "admin.email_test", request, ident.user_id, ok=ok)
    db.commit()
    if not ok:
        raise HTTPException(502, detail)
    return {"ok": True, "detail": detail}


@router.post("/notifications/test")
def notification_test(request: Request, ident: Identity = Depends(require_permission("email.manage")), db: Session = Depends(get_db)):
    from app.services.notify import notify, recipients

    if not recipients(settings_store.get(db, "notifications")):
        raise HTTPException(400, "Add at least one recipient first.")
    n = notify(db, "test", "Test notification", "This is a test of KnowledgeCrate admin notifications.", force=True)
    audit(db, "admin.notification_test", request, ident.user_id, sent=n)
    db.commit()
    if not n:
        raise HTTPException(502, "No notification could be sent. Use 'Send test email' to check the SMTP settings.")
    return {"sent": n}


# ------------------------------------------------------------------ templates
@router.get("/email/templates")
def templates(ident: Identity = Depends(require_permission("email.manage")), db: Session = Depends(get_db)):
    rows = {t.key: t for t in db.execute(select(EmailTemplate)).scalars()}
    out = []
    for key, (subject, body) in mail.DEFAULT_TEMPLATES.items():
        row = rows.get(key)
        out.append({"key": key, "label": mail.TEMPLATE_LABELS[key], "variables": list(mail.TEMPLATE_VARS[key]),
                    "subject": row.subject if row else subject, "body": row.body_text if row else body,
                    "customised": row is not None, "default_subject": subject, "default_body": body,
                    "updated_at": row.updated_at.isoformat() if row else None})
    return out


class TemplateIn(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20_000)


def _template_key(key: str) -> str:
    if key not in mail.DEFAULT_TEMPLATES:
        raise HTTPException(404, "Unknown template.")
    return key


@router.put("/email/templates/{key}")
def put_template(key: str, body: TemplateIn, request: Request, ident: Identity = Depends(require_permission("email.manage")),
                 db: Session = Depends(get_db)):
    _template_key(key)
    if problems := mail.template_problems(key, body.subject, body.body):
        raise HTTPException(400, " ".join(problems))
    row = db.get(EmailTemplate, key) or EmailTemplate(key=key)
    row.subject, row.body_text = body.subject.strip(), body.body
    db.add(row)
    audit(db, "admin.email_template_update", request, ident.user_id, template=key)
    db.commit()
    return {"ok": True}


@router.delete("/email/templates/{key}", status_code=204)
def reset_template(key: str, request: Request, ident: Identity = Depends(require_permission("email.manage")),
                   db: Session = Depends(get_db)):
    _template_key(key)
    row = db.get(EmailTemplate, key)
    if row:
        db.delete(row)
        audit(db, "admin.email_template_reset", request, ident.user_id, template=key)
        db.commit()


@router.post("/email/templates/{key}/preview")
def preview_template(key: str, body: TemplateIn, ident: Identity = Depends(require_permission("email.manage"))):
    from string import Template

    _template_key(key)
    sample = {"code": "123456", "link": f"{get_settings().public_base_url}/auth/magic#token=EXAMPLE",
              "site_url": get_settings().public_base_url, "reason": "turned off from your account settings",
              "title": "Example notification", "body": "Something happened that an administrator should look at."}
    return {"subject": Template(body.subject).safe_substitute(sample), "body": Template(body.body).safe_substitute(sample),
            "problems": mail.template_problems(key, body.subject, body.body)}


# ------------------------------------------------------------------ SEO
_PATH = re.compile(r"^/[a-z0-9/_-]{0,199}$")


@router.get("/seo")
def list_seo(ident: Identity = Depends(require_permission("seo.manage")), db: Session = Depends(get_db)):
    return [{"path": s.path, "title": s.title, "description": s.description, "noindex": s.noindex}
            for s in db.execute(select(SEOMetadata).order_by(SEOMetadata.path)).scalars()]


class SEOIn(BaseModel):
    path: str = Field(max_length=200)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=320)
    noindex: bool = False


@router.put("/seo")
def put_seo(body: SEOIn, request: Request, ident: Identity = Depends(require_permission("seo.manage")), db: Session = Depends(get_db)):
    path = body.path.strip().rstrip("/") or "/"
    if not _PATH.match(path) or path.startswith(("/api", "/admin")):
        raise HTTPException(400, "Use a site path such as /pdf/merge-pdf (not /api or /admin).")
    if any(c in body.title + body.description for c in "<>"):
        raise HTTPException(400, "Titles and descriptions cannot contain < or >.")
    row = db.get(SEOMetadata, path) or SEOMetadata(path=path)
    row.title, row.description, row.noindex = body.title.strip(), body.description.strip(), body.noindex
    db.add(row)
    audit(db, "admin.seo_update", request, ident.user_id, path=path, noindex=body.noindex)
    db.commit()
    return {"ok": True, "path": path}


@router.delete("/seo", status_code=204)
def delete_seo(path: str, request: Request, ident: Identity = Depends(require_permission("seo.manage")), db: Session = Depends(get_db)):
    row = db.get(SEOMetadata, path)
    if row:
        db.delete(row)
        audit(db, "admin.seo_delete", request, ident.user_id, path=path)
        db.commit()
