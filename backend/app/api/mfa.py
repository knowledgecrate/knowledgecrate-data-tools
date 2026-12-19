"""Two-factor authentication (TOTP authenticator app + single-use recovery codes).

Required for anyone with admin access (deps.require_admin_mfa); optional for everyone else.
Sign-in flow: password or magic link succeeds -> if MFA is on, no session is created; instead a
5-minute challenge cookie is set and POST /verify with a code creates the session.
"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import Identity, is_admin, require_verified, set_cookie
from app.models import MFAChallenge, MFARecoveryCode, User, UserSession
from app.security import new_token, token_hash, verify_password
from app.services import crypto, totp
from app.services import email as mail
from app.services.notify import notify_in_new_session
from app.services.ratelimit import rate_limit

router = APIRouter(prefix="/api/v1/auth/mfa", tags=["mfa"])
CHALLENGE_COOKIE = "kc_mfa"
CHALLENGE_TTL = timedelta(minutes=5)
CHALLENGE_MAX_ATTEMPTS = 5
RECOVERY_CODES = 10
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o/1/l/i
SECRET_PURPOSE = "totp-secret"


def now() -> datetime:
    return datetime.now(timezone.utc)


def _audit(db, action, request, actor, **details):
    from app.api.auth import audit

    audit(db, action, request, actor, **details)


def _new_recovery_codes(db: Session, user: User) -> list[str]:
    db.execute(delete(MFARecoveryCode).where(MFARecoveryCode.user_id == user.id))
    codes = []
    for _ in range(RECOVERY_CODES):
        raw = "".join(secrets.choice(_ALPHABET) for _ in range(10))
        code = f"{raw[:5]}-{raw[5:]}"
        db.add(MFARecoveryCode(user_id=user.id, code_hash=token_hash(f"rc:{user.id}:{raw}")))
        codes.append(code)
    return codes


def check_second_factor(db: Session, user: User, code: str) -> str | None:
    """'totp' or 'recovery' if the code is valid (and consumes it), else None."""
    if not user.mfa_enabled_at or not user.mfa_secret_enc:
        return None
    code = (code or "").strip().lower()
    digits = code.replace(" ", "")
    if digits.isdigit():
        step = totp.verify(crypto.decrypt(user.mfa_secret_enc, SECRET_PURPOSE), digits, user.mfa_last_step)
        if step is None:
            return None
        user.mfa_last_step = step
        return "totp"
    raw = code.replace("-", "").replace(" ", "")
    if len(raw) != 10:
        return None
    rc = db.execute(select(MFARecoveryCode).where(MFARecoveryCode.user_id == user.id, MFARecoveryCode.used_at.is_(None),
                                                  MFARecoveryCode.code_hash == token_hash(f"rc:{user.id}:{raw}"))
                    .with_for_update()).scalar_one_or_none()
    if not rc:
        return None
    rc.used_at = now()
    return "recovery"


def begin_challenge(db: Session, user: User, method: str, response: Response) -> dict:
    """Called by password / magic-link sign-in when the account has MFA on."""
    tok = new_token()
    db.add(MFAChallenge(user_id=user.id, token_hash=token_hash(tok), method=method, expires_at=now() + CHALLENGE_TTL))
    set_cookie(response, CHALLENGE_COOKIE, tok, max_age=int(CHALLENGE_TTL.total_seconds()))
    return {"mfa_required": True}


def recovery_left(db: Session, user: User) -> int:
    return len(db.execute(select(MFARecoveryCode.id).where(MFARecoveryCode.user_id == user.id,
                                                           MFARecoveryCode.used_at.is_(None))).all())


# ------------------------------------------------------------------ schemas
class PasswordIn(BaseModel):
    password: str | None = Field(None, max_length=256)


class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=20)


class DisableIn(BaseModel):
    password: str | None = Field(None, max_length=256)
    code: str = Field(min_length=6, max_length=20)


def _reauth(user: User, password: str | None) -> None:
    if user.password_hash and not verify_password(user.password_hash, password or ""):
        raise HTTPException(400, "Your password is incorrect.")


# ------------------------------------------------------------------ endpoints
@router.get("/status")
def status(ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    u = ident.user
    return {"enabled": u.mfa_enabled_at is not None, "pending": u.mfa_enabled_at is None and bool(u.mfa_secret_enc),
            "recovery_codes_left": recovery_left(db, u) if u.mfa_enabled_at else 0,
            "required": is_admin(u), "enabled_at": u.mfa_enabled_at.isoformat() if u.mfa_enabled_at else None}


@router.post("/setup", dependencies=[Depends(rate_limit("mfa-setup", 10, 3600, fail_open=False))])
def setup(body: PasswordIn, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    u = ident.user
    if u.mfa_enabled_at:
        raise HTTPException(409, "Two-factor authentication is already on.")
    _reauth(u, body.password)
    secret = totp.new_secret()
    u.mfa_secret_enc = crypto.encrypt(secret, SECRET_PURPOSE)
    u.mfa_last_step = None
    db.commit()
    uri = totp.otpauth_uri(secret, u.email)
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": totp.qr_svg(uri)}


@router.post("/enable", dependencies=[Depends(rate_limit("mfa-enable", 10, 900, fail_open=False))])
def enable(body: CodeIn, request: Request, bg: BackgroundTasks, ident: Identity = Depends(require_verified),
           db: Session = Depends(get_db)):
    u = ident.user
    if u.mfa_enabled_at or not u.mfa_secret_enc:
        raise HTTPException(409, "Start the setup first.")
    step = totp.verify(crypto.decrypt(u.mfa_secret_enc, SECRET_PURPOSE), body.code, None)
    if step is None:
        raise HTTPException(400, "That code didn't match. Check the time on your phone and try the newest code.")
    u.mfa_enabled_at, u.mfa_last_step = now(), step
    codes = _new_recovery_codes(db, u)
    # this session just proved the second factor; every other session must sign in again
    if ident.session:
        ident.session.mfa_verified_at = now()
        db.execute(update(UserSession).where(UserSession.user_id == u.id, UserSession.id != ident.session.id,
                                             UserSession.revoked_at.is_(None)).values(revoked_at=now()))
    _audit(db, "auth.mfa_enabled", request, u.id)
    db.commit()
    subj, txt = mail.render(db, "mfa_enabled")
    bg.add_task(mail.send, u.email, subj, txt)
    return {"recovery_codes": codes}


@router.post("/disable", dependencies=[Depends(rate_limit("mfa-disable", 10, 900, fail_open=False))])
def disable(body: DisableIn, request: Request, bg: BackgroundTasks, ident: Identity = Depends(require_verified),
            db: Session = Depends(get_db)):
    u = ident.user
    if not u.mfa_enabled_at:
        raise HTTPException(409, "Two-factor authentication is not on.")
    _reauth(u, body.password)
    if not check_second_factor(db, u, body.code):
        db.commit()  # keep the consumed step / attempt
        raise HTTPException(400, "That code didn't match.")
    clear_mfa(db, u)
    _audit(db, "auth.mfa_disabled", request, u.id, admin=is_admin(u))
    db.commit()
    subj, txt = mail.render(db, "mfa_disabled", reason="turned off from your account settings")
    bg.add_task(mail.send, u.email, subj, txt)
    if is_admin(u):
        bg.add_task(notify_in_new_session, "security", "An administrator turned off two-factor authentication",
                    "An account with admin access turned off two-factor authentication. It cannot use the admin area until it is turned back on.")
    return {"ok": True}


def clear_mfa(db: Session, u: User) -> None:
    u.mfa_secret_enc = u.mfa_enabled_at = u.mfa_last_step = None
    db.execute(delete(MFARecoveryCode).where(MFARecoveryCode.user_id == u.id))
    db.execute(update(UserSession).where(UserSession.user_id == u.id).values(mfa_verified_at=None))


@router.post("/recovery-codes", dependencies=[Depends(rate_limit("mfa-codes", 10, 900, fail_open=False))])
def regenerate(body: CodeIn, request: Request, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    u = ident.user
    if not u.mfa_enabled_at:
        raise HTTPException(409, "Two-factor authentication is not on.")
    if check_second_factor(db, u, body.code) != "totp":
        db.commit()
        raise HTTPException(400, "Enter a current code from your authenticator app.")
    codes = _new_recovery_codes(db, u)
    _audit(db, "auth.mfa_recovery_regenerated", request, u.id)
    db.commit()
    return {"recovery_codes": codes}


@router.post("/verify", dependencies=[Depends(rate_limit("mfa-verify", 20, 900, fail_open=False))])
def verify(body: CodeIn, request: Request, response: Response, db: Session = Depends(get_db)):
    from app.api.auth import me_view, start_session

    tok = request.cookies.get(CHALLENGE_COOKIE)
    ch = None
    if tok and len(tok) <= 200:
        ch = db.execute(select(MFAChallenge).where(MFAChallenge.token_hash == token_hash(tok)).with_for_update()).scalar_one_or_none()
    if not ch or ch.consumed_at or ch.expires_at < now() or ch.attempts >= CHALLENGE_MAX_ATTEMPTS:
        raise HTTPException(400, "Your sign-in timed out. Please sign in again.")
    ch.attempts += 1
    user = db.get(User, ch.user_id)
    from app.models import UserStatus

    if not user or user.status != UserStatus.ACTIVE:
        db.commit()
        raise HTTPException(400, "Your sign-in timed out. Please sign in again.")
    # per-account limit too, so guesses can't be spread over many IPs
    try:
        from app.services.ratelimit import hit

        account_ok = hit("mfa-account", str(user.id), 20, 3600)
    except Exception:  # noqa: BLE001
        raise HTTPException(503, "Service temporarily unavailable.") from None
    if not account_ok:
        db.commit()
        raise HTTPException(429, "Too many two-factor attempts for this account. Try again in an hour.")
    kind = check_second_factor(db, user, body.code)
    if not kind:
        _audit(db, "auth.mfa_failed", request, user.id)
        db.commit()
        left = CHALLENGE_MAX_ATTEMPTS - ch.attempts
        raise HTTPException(400, f"That code didn't match. {left} attempt{'s' if left != 1 else ''} left." if left else
                            "Too many wrong codes. Please sign in again.")
    ch.consumed_at = now()
    start_session(db, user, request, response, mfa_verified=True)
    response.delete_cookie(CHALLENGE_COOKIE, path="/")
    _audit(db, "auth.login", request, user.id, method=ch.method, mfa=kind)
    db.commit()
    return me_view(user)
