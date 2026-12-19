"""Request identity: authenticated user session, anonymous session, CSRF."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import AnonymousSession, ApiKey, User, UserSession, UserStatus
from app.security import client_ip, constant_eq, ip_hash, new_token, token_hash

SESSION_COOKIE = "kc_session"
ANON_COOKIE = "kc_anon"
CSRF_COOKIE = "kc_csrf"
CSRF_HEADER = "x-csrf-token"
API_KEY_PREFIX = "kc_"
# API keys are accepted only here (the jobs API). Account, admin and auth endpoints refuse them.
API_PATHS = ("/api/v1/jobs", "/api/v1/quota", "/api/v1/me/jobs", "/api/v1/catalogue", "/api/v1/tools/", "/api/v1/fx",
             "/api/v1/workflows", "/api/v1/me/workflows")


def set_cookie(response: Response, name: str, value: str, max_age: int, http_only: bool = True) -> None:
    response.set_cookie(
        name, value, max_age=max_age, httponly=http_only, secure=get_settings().cookie_secure, samesite="lax", path="/"
    )


@dataclass
class Identity:
    user: User | None
    session: UserSession | None
    anon: AnonymousSession | None
    ip_hash: str
    api_key: ApiKey | None = None  # set when the request is authenticated with an API key

    @property
    def user_id(self) -> uuid.UUID | None:
        return self.user.id if self.user else None

    @property
    def anon_id(self) -> uuid.UUID | None:
        return self.anon.id if self.anon else None


def _load_user_session(db: Session, request: Request) -> tuple[User | None, UserSession | None]:
    tok = request.cookies.get(SESSION_COOKIE)
    if not tok or len(tok) > 200:
        return None, None
    now = datetime.now(timezone.utc)
    sess = db.execute(select(UserSession).where(UserSession.token_hash == token_hash(tok))).scalar_one_or_none()
    if not sess or sess.revoked_at or sess.expires_at < now:
        return None, None
    user = db.get(User, sess.user_id)
    if not user or user.status not in (UserStatus.ACTIVE, UserStatus.PENDING):
        return None, None
    if now - sess.last_seen_at > timedelta(minutes=5):
        sess.last_seen_at = now
        db.commit()
    return user, sess


def bearer_token(request: Request) -> str | None:
    h = request.headers.get("authorization", "")
    return h[7:].strip() if h[:7].lower() == "bearer " else None


def is_api_path(path: str) -> bool:
    return path.startswith(API_PATHS)


def _api_identity(db: Session, request: Request, tok: str) -> Identity:
    """Authorization: Bearer kc_... -> the key's owner. Cookies are ignored for these requests."""
    from app.services import settings_store

    unauthorized = {"WWW-Authenticate": "Bearer"}
    if not is_api_path(request.url.path):
        raise HTTPException(403, "API keys can only be used with the jobs API.")
    if not settings_store.get(db, "api").get("enabled", True):
        raise HTTPException(403, "The KnowledgeCrate API is turned off at the moment.")
    if not tok.startswith(API_KEY_PREFIX) or len(tok) > 200:
        raise HTTPException(401, "Invalid API key.", headers=unauthorized)
    key = db.execute(select(ApiKey).where(ApiKey.token_hash == token_hash(tok))).scalar_one_or_none()
    if not key or key.revoked_at:
        raise HTTPException(401, "Invalid or revoked API key.", headers=unauthorized)
    user = db.get(User, key.user_id)
    if not user or user.status != UserStatus.ACTIVE or not user.email_verified_at:
        raise HTTPException(401, "This API key's account is not active.", headers=unauthorized)
    now = datetime.now(timezone.utc)
    if not key.last_used_at or now - key.last_used_at > timedelta(minutes=5):
        key.last_used_at = now
        db.commit()
    return Identity(user=user, session=None, anon=None, ip_hash=ip_hash(client_ip(request)), api_key=key)


def get_identity(request: Request, db: Session = Depends(get_db)) -> Identity:
    tok = bearer_token(request)
    if tok is not None:
        return _api_identity(db, request, tok)
    user, sess = _load_user_session(db, request)
    anon = None
    tok = request.cookies.get(ANON_COOKIE)
    if tok and len(tok) <= 200:
        anon = db.execute(select(AnonymousSession).where(AnonymousSession.token_hash == token_hash(tok))).scalar_one_or_none()
        if anon and anon.expires_at < datetime.now(timezone.utc):
            anon = None
    return Identity(user=user, session=sess, anon=anon, ip_hash=ip_hash(client_ip(request)))


def ensure_anon(db: Session, ident: Identity, response: Response) -> AnonymousSession:
    """Create an anonymous session (strictly necessary cookie) when a guest starts a job."""
    if ident.anon:
        return ident.anon
    tok = new_token()
    anon = AnonymousSession(
        token_hash=token_hash(tok), ip_hash=ident.ip_hash, expires_at=datetime.now(timezone.utc) + timedelta(days=1)
    )
    db.add(anon)
    db.flush()
    set_cookie(response, ANON_COOKIE, tok, max_age=86400)
    ident.anon = anon
    return anon


def require_user(ident: Identity = Depends(get_identity)) -> Identity:
    if not ident.user:
        raise HTTPException(401, "Please sign in.")
    return ident


def require_verified(ident: Identity = Depends(require_user)) -> Identity:
    if ident.user.status != UserStatus.ACTIVE:
        raise HTTPException(403, "Please verify your email address first.")
    return ident


def user_permissions(user: User) -> set[str]:
    if user.is_super_admin:
        return {"*"}
    return {p.code for r in user.roles for p in r.permissions}


def is_admin(user: User) -> bool:
    return user.is_super_admin or bool(user.roles)


def require_admin_mfa(ident: Identity) -> None:
    """Every admin action needs a session that passed two-factor authentication."""
    if ident.session is not None and ident.session.mfa_verified_at is not None:
        return
    if ident.user.mfa_enabled_at is None:
        raise HTTPException(403, {"code": "mfa_setup_required",
                                  "message": "Turn on two-factor authentication in your account to use the admin area."})
    raise HTTPException(403, {"code": "mfa_required", "message": "Sign out and sign in again with your two-factor code."})


def require_permission(code: str):
    def dep(ident: Identity = Depends(require_verified)) -> Identity:
        perms = user_permissions(ident.user)
        if "*" not in perms and code not in perms:
            raise HTTPException(403, "You do not have permission for this action.")
        require_admin_mfa(ident)
        return ident

    return dep


def require_super_admin(ident: Identity = Depends(require_verified)) -> Identity:
    if not ident.user.is_super_admin:
        raise HTTPException(403, "Super admin only.")
    require_admin_mfa(ident)
    return ident


def admin_ip_guard(request: Request, db: Session = Depends(get_db)) -> None:
    """Optional: restrict the admin API to IPs/hashes on the allow list (Settings → security)."""
    from app.services import iprules, settings_store

    if not settings_store.get(db, "security").get("admin_ip_allowlist"):
        return
    ip = client_ip(request)
    if iprules.decide(db, ip, ip_hash(ip)) != "allow":
        raise HTTPException(403, "The admin area is restricted to approved networks.")


def check_csrf(request: Request) -> None:
    """Double-submit cookie + Origin check for every state-changing API request."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    # API-key requests carry no ambient credentials (cookies are ignored for them), and a browser can't
    # add an Authorization header cross-site without a CORS preflight, which this API never grants.
    if bearer_token(request) is not None and is_api_path(request.url.path):
        return
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not header or not constant_eq(cookie, header):
        raise HTTPException(403, "CSRF check failed. Reload the page and try again.")
    origin = request.headers.get("origin")
    if origin:
        allowed = get_settings().public_base_url.rstrip("/")
        host = request.headers.get("host", "")
        if origin.rstrip("/") != allowed and origin.split("://", 1)[-1] != host:
            raise HTTPException(403, "Cross-origin request blocked.")
