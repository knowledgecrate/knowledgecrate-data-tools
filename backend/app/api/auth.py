from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    Identity,
    get_identity,
    is_admin,
    require_user,
    set_cookie,
    user_permissions,
)
from app.models import (
    AuditLog,
    ConsentRecord,
    DataRequest,
    Job,
    MagicLink,
    OTPCode,
    OTPPurpose,
    PasswordResetToken,
    User,
    UserSession,
    UserStatus,
)
from app.security import (
    client_ip,
    hash_password,
    ip_hash,
    new_otp,
    new_token,
    password_problems,
    token_hash,
    verify_password,
)
from app.services import email as mail
from app.services import settings_store, storage
from app.services.ratelimit import rate_limit

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
GENERIC = {"message": "If the address can be used, we have sent an email with next steps."}
OTP_TTL = timedelta(minutes=10)
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN = timedelta(seconds=60)


def now() -> datetime:
    return datetime.now(timezone.utc)


def norm(email: str) -> str:
    return email.strip().lower()


def audit(db: Session, action: str, request: Request | None, actor: uuid.UUID | None = None, **details) -> None:
    db.add(AuditLog(actor_user_id=actor, action=action, details=details,
                    ip_hash=ip_hash(client_ip(request)) if request else None))


def start_session(db: Session, user: User, request: Request, response: Response, mfa_verified: bool = False) -> None:
    tok, csrf = new_token(), new_token()
    days = get_settings().session_days
    db.add(UserSession(user_id=user.id, token_hash=token_hash(tok), csrf_token_hash=token_hash(csrf),
                       ip_hash=ip_hash(client_ip(request)), user_agent=(request.headers.get("user-agent") or "")[:300],
                       expires_at=now() + timedelta(days=days), mfa_verified_at=now() if mfa_verified else None))
    user.last_login_at = now()
    set_cookie(response, SESSION_COOKIE, tok, max_age=days * 86400)
    set_cookie(response, CSRF_COOKIE, csrf, max_age=days * 86400, http_only=False)


def me_view(user: User) -> dict:
    return {
        "id": str(user.id), "email": user.email, "display_name": user.display_name, "status": user.status.value,
        "verified": user.email_verified_at is not None, "is_super_admin": user.is_super_admin,
        "permissions": sorted(user_permissions(user)), "created_at": user.created_at.isoformat(),
        "mfa_enabled": user.mfa_enabled_at is not None, "is_admin": is_admin(user),
    }


def _issue_otp(db: Session, user: User, purpose: OTPPurpose) -> str | None:
    last = db.execute(select(OTPCode).where(OTPCode.user_id == user.id, OTPCode.purpose == purpose)
                      .order_by(OTPCode.created_at.desc()).limit(1)).scalar_one_or_none()
    if last and now() - last.created_at < OTP_RESEND_COOLDOWN:
        return None
    db.execute(update(OTPCode).where(OTPCode.user_id == user.id, OTPCode.purpose == purpose, OTPCode.consumed_at.is_(None))
               .values(consumed_at=now()))  # only the newest code is valid
    code = new_otp()
    db.add(OTPCode(user_id=user.id, purpose=purpose, code_hash=token_hash(f"{user.id}:{purpose.value}:{code}"),
                   expires_at=now() + OTP_TTL))
    return code


def _check_otp(db: Session, user: User, purpose: OTPPurpose, code: str) -> bool:
    otp = db.execute(select(OTPCode).where(OTPCode.user_id == user.id, OTPCode.purpose == purpose,
                                           OTPCode.consumed_at.is_(None)).order_by(OTPCode.created_at.desc())
                     .limit(1).with_for_update()).scalar_one_or_none()
    if not otp or otp.expires_at < now() or otp.attempts >= OTP_MAX_ATTEMPTS:
        return False
    otp.attempts += 1
    if otp.code_hash != token_hash(f"{user.id}:{purpose.value}:{code}"):
        db.commit()
        return False
    otp.consumed_at = now()
    return True


# ------------------------------------------------------------------ schemas
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    display_name: str | None = Field(None, max_length=120)
    accept_terms: bool
    birth_date: date  # only compared with today, never stored or logged


class EmailIn(BaseModel):
    email: EmailStr


class VerifyIn(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=256)


class TokenIn(BaseModel):
    token: str = Field(max_length=200)


class ResetIn(BaseModel):
    token: str = Field(max_length=200)
    password: str = Field(max_length=256)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


class ProfileIn(BaseModel):
    display_name: str | None = Field(None, max_length=120)
    marketing_opt_in: bool | None = None


class DeleteIn(BaseModel):
    password: str | None = Field(None, max_length=256)
    code: str | None = Field(None, pattern=r"^\d{6}$")


MIN_AGE = 18


def _check_age(born: date) -> None:
    today = now().date()
    if born > today or today.year - born.year > 120:
        raise HTTPException(400, "Please enter your date of birth.")
    if today.year - born.year - ((today.month, today.day) < (born.month, born.day)) < MIN_AGE:
        raise HTTPException(403, f"You must be at least {MIN_AGE} to create an account. You can use the tools without one.")


# ------------------------------------------------------------------ endpoints
@router.get("/csrf")
def csrf(request: Request, response: Response):
    tok = request.cookies.get(CSRF_COOKIE) or new_token()
    set_cookie(response, CSRF_COOKIE, tok, max_age=14 * 86400, http_only=False)
    return {"csrf": tok}


@router.post("/register", status_code=202, dependencies=[Depends(rate_limit("register", 5, 3600, fail_open=False))])
def register(body: RegisterIn, request: Request, bg: BackgroundTasks, db: Session = Depends(get_db)):
    if not settings_store.get(db, "registration")["enabled"]:
        raise HTTPException(403, "Registration is currently closed.")
    if not body.accept_terms:
        raise HTTPException(400, "You must accept the Terms and Privacy Policy.")
    _check_age(body.birth_date)
    if problems := password_problems(body.password):
        raise HTTPException(400, " ".join(problems))
    existing = db.execute(select(User).where(User.email_normalized == norm(body.email))).scalar_one_or_none()
    if existing:
        if existing.status == UserStatus.PENDING:
            code = _issue_otp(db, existing, OTPPurpose.VERIFY_EMAIL)
            db.commit()
            if code:
                subj, txt = mail.render(db, "verify_email", code=code)
                bg.add_task(mail.send, existing.email, subj, txt)
        return GENERIC  # never reveal whether the address is registered
    user = User(email=str(body.email), email_normalized=norm(body.email), password_hash=hash_password(body.password),
                display_name=body.display_name)
    db.add(user)
    db.flush()
    code = _issue_otp(db, user, OTPPurpose.VERIFY_EMAIL)
    audit(db, "user.register", request, user.id, age_checked=True)
    db.commit()
    subj, txt = mail.render(db, "verify_email", code=code)
    bg.add_task(mail.send, user.email, subj, txt)
    return GENERIC


@router.post("/resend-code", status_code=202, dependencies=[Depends(rate_limit("otp-resend", 5, 3600, fail_open=False))])
def resend(body: EmailIn, bg: BackgroundTasks, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.email_normalized == norm(body.email))).scalar_one_or_none()
    if user and user.status == UserStatus.PENDING:
        code = _issue_otp(db, user, OTPPurpose.VERIFY_EMAIL)
        db.commit()
        if code:
            subj, txt = mail.render(db, "verify_email", code=code)
            bg.add_task(mail.send, user.email, subj, txt)
    return GENERIC


@router.post("/verify-email", dependencies=[Depends(rate_limit("otp-verify", 10, 900, fail_open=False))])
def verify_email(body: VerifyIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.email_normalized == norm(body.email))).scalar_one_or_none()
    if not user or user.status != UserStatus.PENDING or not _check_otp(db, user, OTPPurpose.VERIFY_EMAIL, body.code):
        raise HTTPException(400, "Invalid or expired code.")
    user.status = UserStatus.ACTIVE
    user.email_verified_at = now()
    start_session(db, user, request, response)
    audit(db, "user.verify_email", request, user.id)
    db.commit()
    return me_view(user)


@router.post("/login", dependencies=[Depends(rate_limit("login", 10, 900, fail_open=False))])
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.email_normalized == norm(body.email))).scalar_one_or_none()
    ok = verify_password(user.password_hash if user else None, body.password)
    if not user or not ok or user.status in (UserStatus.DISABLED, UserStatus.DELETED):
        audit(db, "auth.login_failed", request, user.id if user else None)
        db.commit()
        raise HTTPException(401, "Incorrect email or password.")
    if user.status == UserStatus.PENDING:
        raise HTTPException(403, "Please verify your email address first.")
    if user.mfa_enabled_at:
        from app.api.mfa import begin_challenge

        out = begin_challenge(db, user, "password", response)
        audit(db, "auth.mfa_challenge", request, user.id, method="password")
        db.commit()
        return out
    start_session(db, user, request, response)
    audit(db, "auth.login", request, user.id, method="password")
    db.commit()
    return me_view(user)


@router.post("/magic-link", status_code=202, dependencies=[Depends(rate_limit("magic", 5, 3600, fail_open=False))])
def magic_link(body: EmailIn, bg: BackgroundTasks, db: Session = Depends(get_db)):
    if not settings_store.get(db, "registration")["magic_links_enabled"]:
        raise HTTPException(403, "Magic links are disabled.")
    user = db.execute(select(User).where(User.email_normalized == norm(body.email))).scalar_one_or_none()
    if user and user.status == UserStatus.ACTIVE:
        tok = new_token()
        db.add(MagicLink(user_id=user.id, token_hash=token_hash(tok), expires_at=now() + timedelta(minutes=15)))
        db.commit()
        link = f"{get_settings().public_base_url}/auth/magic#token={tok}"  # fragment: never sent in Referer/logs
        subj, txt = mail.render(db, "magic_link", link=link)
        bg.add_task(mail.send, user.email, subj, txt)
    return GENERIC


@router.post("/magic-link/consume", dependencies=[Depends(rate_limit("magic-consume", 20, 900, fail_open=False))])
def magic_consume(body: TokenIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ml = db.execute(select(MagicLink).where(MagicLink.token_hash == token_hash(body.token)).with_for_update()).scalar_one_or_none()
    if not ml or ml.consumed_at or ml.expires_at < now():
        raise HTTPException(400, "This sign-in link is invalid or has expired.")
    user = db.get(User, ml.user_id)
    if not user or user.status != UserStatus.ACTIVE:
        raise HTTPException(400, "This sign-in link is invalid or has expired.")
    ml.consumed_at = now()
    if user.mfa_enabled_at:
        from app.api.mfa import begin_challenge

        out = begin_challenge(db, user, "magic_link", response)
        audit(db, "auth.mfa_challenge", request, user.id, method="magic_link")
        db.commit()
        return out
    start_session(db, user, request, response)
    audit(db, "auth.login", request, user.id, method="magic_link")
    db.commit()
    return me_view(user)


@router.post("/password-reset", status_code=202, dependencies=[Depends(rate_limit("pwreset", 5, 3600, fail_open=False))])
def password_reset_request(body: EmailIn, bg: BackgroundTasks, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.email_normalized == norm(body.email))).scalar_one_or_none()
    if user and user.status in (UserStatus.ACTIVE, UserStatus.PENDING):
        tok = new_token()
        db.add(PasswordResetToken(user_id=user.id, token_hash=token_hash(tok), expires_at=now() + timedelta(minutes=30)))
        db.commit()
        link = f"{get_settings().public_base_url}/auth/reset#token={tok}"
        subj, txt = mail.render(db, "password_reset", link=link)
        bg.add_task(mail.send, user.email, subj, txt)
    return GENERIC


@router.post("/password-reset/confirm", dependencies=[Depends(rate_limit("pwreset-confirm", 10, 900, fail_open=False))])
def password_reset_confirm(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    prt = db.execute(select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash(body.token))
                     .with_for_update()).scalar_one_or_none()
    if not prt or prt.consumed_at or prt.expires_at < now():
        raise HTTPException(400, "This reset link is invalid or has expired.")
    if problems := password_problems(body.password):
        raise HTTPException(400, " ".join(problems))
    user = db.get(User, prt.user_id)
    user.password_hash = hash_password(body.password)
    if user.status == UserStatus.PENDING:  # proved control of the mailbox
        user.status, user.email_verified_at = UserStatus.ACTIVE, now()
    prt.consumed_at = now()
    db.execute(update(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None)).values(revoked_at=now()))
    audit(db, "auth.password_reset", request, user.id)
    db.commit()
    return {"message": "Password updated. Please sign in."}


@router.post("/logout")
def logout(response: Response, ident: Identity = Depends(get_identity), db: Session = Depends(get_db)):
    if ident.session:
        ident.session.revoked_at = now()
        db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(ident: Identity = Depends(get_identity)):
    return me_view(ident.user) if ident.user else None


@router.patch("/me")
def update_profile(body: ProfileIn, ident: Identity = Depends(require_user), db: Session = Depends(get_db)):
    if body.display_name is not None:
        ident.user.display_name = body.display_name.strip() or None
    if body.marketing_opt_in is not None:
        ident.user.marketing_opt_in = body.marketing_opt_in
    db.commit()
    return me_view(ident.user)


@router.post("/change-password", dependencies=[Depends(rate_limit("pwchange", 10, 900, fail_open=False))])
def change_password(body: ChangePasswordIn, request: Request, ident: Identity = Depends(require_user), db: Session = Depends(get_db)):
    if not verify_password(ident.user.password_hash, body.current_password):
        raise HTTPException(400, "Current password is incorrect.")
    if problems := password_problems(body.new_password):
        raise HTTPException(400, " ".join(problems))
    ident.user.password_hash = hash_password(body.new_password)
    db.execute(update(UserSession).where(UserSession.user_id == ident.user.id, UserSession.id != ident.session.id,
                                         UserSession.revoked_at.is_(None)).values(revoked_at=now()))
    audit(db, "auth.password_change", request, ident.user.id)
    db.commit()
    return {"ok": True}


@router.get("/sessions")
def sessions(ident: Identity = Depends(require_user), db: Session = Depends(get_db)):
    rows = db.execute(select(UserSession).where(UserSession.user_id == ident.user.id, UserSession.revoked_at.is_(None),
                                                UserSession.expires_at > now()).order_by(UserSession.last_seen_at.desc())).scalars()
    return [{"id": str(s.id), "user_agent": s.user_agent, "created_at": s.created_at.isoformat(),
             "last_seen_at": s.last_seen_at.isoformat(), "current": s.id == ident.session.id} for s in rows]


@router.delete("/sessions/{session_id}")
def revoke_session(session_id: uuid.UUID, ident: Identity = Depends(require_user), db: Session = Depends(get_db)):
    s = db.get(UserSession, session_id)
    if not s or s.user_id != ident.user.id:
        raise HTTPException(404, "Session not found.")
    s.revoked_at = now()
    db.commit()
    return {"ok": True}


@router.get("/export")
def export_my_data(ident: Identity = Depends(require_user), db: Session = Depends(get_db)):
    """Right of access / data portability (GDPR Art. 15 & 20, DPDPA s.11)."""
    from app.models import ApiKey, Invoice, MailConnection, MailRule, MailRun, PlanGrant, PlanRequest, WebhookEndpoint, Workflow
    from app.services import invoices, plans
    u = ident.user
    jobs = db.execute(select(Job).where(Job.user_id == u.id)).scalars().all()
    consents = db.execute(select(ConsentRecord).where(ConsentRecord.user_id == u.id)).scalars().all()
    return {
        "account": me_view(u) | {"marketing_opt_in": u.marketing_opt_in,
                                 "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None},
        "sessions": sessions(ident, db),
        "jobs": [{"id": str(j.id), "tool": j.tool_slug, "state": j.state.value, "created_at": j.created_at.isoformat()} for j in jobs],
        "consents": [{"version": c.policy_version, "choices": c.choices, "at": c.created_at.isoformat()} for c in consents],
        "plan_passes": [plans.grant_view(g) for g in db.execute(select(PlanGrant).where(PlanGrant.user_id == u.id)).scalars()],
        "plan_requests": [plans.request_view(r) for r in db.execute(select(PlanRequest).where(PlanRequest.user_id == u.id)).scalars()],
        "invoices": [invoices.view(i) | {"details": i.data} for i in db.execute(select(Invoice).where(Invoice.user_id == u.id)).scalars()],
        "api_keys": [{"name": k.name, "prefix": k.prefix, "created_at": k.created_at.isoformat(),
                      "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
                      "revoked_at": k.revoked_at.isoformat() if k.revoked_at else None}
                     for k in db.execute(select(ApiKey).where(ApiKey.user_id == u.id)).scalars()],
        "webhooks": [{"url": e.url, "created_at": e.created_at.isoformat(), "enabled": e.disabled_at is None}
                     for e in db.execute(select(WebhookEndpoint).where(WebhookEndpoint.user_id == u.id)).scalars()],
        "workflows": [{"name": w.name, "steps": w.steps, "branch": w.branch, "created_at": w.created_at.isoformat()}
                      for w in db.execute(select(Workflow).where(Workflow.user_id == u.id)).scalars()],
        "mail_automation": {
            "mailbox": [{"host": c.host, "username": c.username, "folder": c.folder, "created_at": c.created_at.isoformat(),
                         "enabled": c.disabled_at is None, "note": "The app password is stored encrypted and not exported."}
                        for c in db.execute(select(MailConnection).where(MailConnection.user_id == u.id)).scalars()],
            "rules": [{"name": r.name, "from_contains": r.from_contains, "subject_contains": r.subject_contains, "source": r.source,
                       "enabled": r.enabled, "send_results": r.send_results, "created_at": r.created_at.isoformat()}
                      for r in db.execute(select(MailRule).where(MailRule.user_id == u.id)).scalars()],
            "activity_last_7_days": [{"rule": r.rule_name, "sender": r.sender, "subject": r.subject, "status": r.status,
                                      "at": r.created_at.isoformat()}
                                     for r in db.execute(select(MailRun).where(MailRun.user_id == u.id)).scalars()],
        },
        "note": "Uploaded files are deleted automatically after the retention period and are not included.",
    }


@router.post("/delete-code", status_code=202, dependencies=[Depends(rate_limit("delete-code", 5, 3600, fail_open=False))])
def delete_code(bg: BackgroundTasks, ident: Identity = Depends(require_user), db: Session = Depends(get_db)):
    """For accounts without a password (magic-link only) deletion is confirmed by an emailed code."""
    code = _issue_otp(db, ident.user, OTPPurpose.DELETE_ACCOUNT)
    db.commit()
    if code:
        subj, txt = mail.render(db, "verify_email", code=code)
        bg.add_task(mail.send, ident.user.email, subj, txt)
    return {"message": "We sent a confirmation code to your email."}


@router.post("/delete-account", dependencies=[Depends(rate_limit("delete", 5, 3600, fail_open=False))])
def delete_account(body: DeleteIn, request: Request, response: Response, bg: BackgroundTasks,
                   ident: Identity = Depends(require_user), db: Session = Depends(get_db)):
    """Right to erasure (GDPR Art. 17, DPDPA s.12, CCPA §1798.105)."""
    u = ident.user
    ok = (body.password and verify_password(u.password_hash, body.password)) or \
         (body.code and _check_otp(db, u, OTPPurpose.DELETE_ACCOUNT, body.code))
    if not ok:
        raise HTTPException(400, "Confirmation failed.")
    if u.is_super_admin:
        raise HTTPException(409, "Transfer super-admin rights before deleting this account.")
    email_addr = u.email
    for j in db.execute(select(Job).where(Job.user_id == u.id)).scalars():
        storage.remove_job_dirs(j.id)
    db.execute(delete(Job).where(Job.user_id == u.id))
    db.add(DataRequest(user_id=None, kind="erasure", status="completed", resolved_at=now(),
                       details="Account self-deleted"))
    audit(db, "user.delete", request, None, user_ref=token_hash(str(u.id))[:16])
    db.delete(u)  # cascades: sessions, OTPs, links, tokens, roles
    db.commit()
    subj, txt = mail.render(db, "account_deleted")
    bg.add_task(mail.send, email_addr, subj, txt)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}
