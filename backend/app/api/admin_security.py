"""Admin: roles & permissions, other users' sessions and two-factor, IP block/allow rules."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.auth import audit
from app.db import get_db
from app.deps import Identity, admin_ip_guard, require_permission, require_super_admin
from app.models import AdminPermission, AdminRole, IPRule, User, UserRole, UserSession
from app.security import client_ip, ip_hash
from app.services import iprules, settings_store
from app.services.notify import notify_in_new_session

router = APIRouter(prefix="/api/v1/admin", tags=["admin"], dependencies=[Depends(admin_ip_guard)])


def now() -> datetime:
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ roles
@router.get("/permissions")
def permissions(ident: Identity = Depends(require_permission("users.view")), db: Session = Depends(get_db)):
    return [{"code": p.code, "description": p.description} for p in db.execute(select(AdminPermission).order_by(AdminPermission.code)).scalars()]


def role_view(db: Session, r: AdminRole) -> dict:
    users = db.scalar(select(func.count()).select_from(UserRole).where(UserRole.role_id == r.id))
    return {"id": r.id, "name": r.name, "description": r.description, "builtin": r.is_builtin,
            "permissions": sorted(p.code for p in r.permissions), "users": users}


@router.get("/roles")
def roles(ident: Identity = Depends(require_permission("users.view")), db: Session = Depends(get_db)):
    return [role_view(db, r) for r in db.execute(select(AdminRole).order_by(AdminRole.id)).scalars()]


class RoleIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    description: str | None = Field(None, max_length=255)
    permissions: list[str] = Field(default_factory=list, max_length=100)


def _perms(db: Session, codes: list[str]) -> list[AdminPermission]:
    found = list(db.execute(select(AdminPermission).where(AdminPermission.code.in_(codes))).scalars())
    if len(found) != len(set(codes)):
        raise HTTPException(400, "Unknown permission.")
    return found


@router.post("/roles", status_code=201)
def create_role(body: RoleIn, request: Request, ident: Identity = Depends(require_super_admin), db: Session = Depends(get_db)):
    name = body.name.strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{1,59}", name):
        raise HTTPException(400, "Role names use lower-case letters, digits, - and _.")
    if db.execute(select(AdminRole).where(AdminRole.name == name)).scalar_one_or_none():
        raise HTTPException(409, "A role with that name exists.")
    r = AdminRole(name=name, description=body.description, permissions=_perms(db, body.permissions))
    db.add(r)
    db.flush()
    audit(db, "admin.role_create", request, ident.user_id, role=name, permissions=sorted(body.permissions))
    db.commit()
    return role_view(db, r)


class RolePatch(BaseModel):
    description: str | None = Field(None, max_length=255)
    permissions: list[str] | None = Field(None, max_length=100)


@router.patch("/roles/{role_id}")
def patch_role(role_id: int, body: RolePatch, request: Request, bg: BackgroundTasks,
               ident: Identity = Depends(require_super_admin), db: Session = Depends(get_db)):
    r = db.get(AdminRole, role_id)
    if not r:
        raise HTTPException(404)
    if body.description is not None:
        r.description = body.description
    if body.permissions is not None:
        before = sorted(p.code for p in r.permissions)
        r.permissions = _perms(db, body.permissions)
        if before != sorted(body.permissions):
            bg.add_task(notify_in_new_session, "security", f"Permissions of role '{r.name}' changed",
                        f"Before: {', '.join(before) or 'none'}\nAfter: {', '.join(sorted(body.permissions)) or 'none'}")
    audit(db, "admin.role_update", request, ident.user_id, role=r.name, permissions=body.permissions)
    db.commit()
    return role_view(db, r)


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(role_id: int, request: Request, ident: Identity = Depends(require_super_admin), db: Session = Depends(get_db)):
    r = db.get(AdminRole, role_id)
    if not r:
        return
    if r.is_builtin:
        raise HTTPException(400, "Built-in roles can be edited but not deleted.")
    audit(db, "admin.role_delete", request, ident.user_id, role=r.name)
    db.delete(r)
    db.commit()


# ------------------------------------------------------------------ other users' sessions and MFA
@router.get("/users/{user_id}/sessions")
def user_sessions(user_id: uuid.UUID, ident: Identity = Depends(require_permission("security.manage")), db: Session = Depends(get_db)):
    rows = db.execute(select(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None),
                                                UserSession.expires_at > now()).order_by(UserSession.last_seen_at.desc())).scalars()
    return [{"id": str(s.id), "user_agent": s.user_agent, "created_at": s.created_at.isoformat(),
             "last_seen_at": s.last_seen_at.isoformat(), "mfa": s.mfa_verified_at is not None,
             "source": (s.ip_hash or "")[:12], "current": ident.session is not None and s.id == ident.session.id} for s in rows]


def _target(db: Session, ident: Identity, user_id: uuid.UUID) -> User:
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404)
    if u.is_super_admin and not ident.user.is_super_admin:
        raise HTTPException(403, "Only a super admin can manage a super admin.")
    return u


@router.delete("/users/{user_id}/sessions/{session_id}")
def revoke_user_session(user_id: uuid.UUID, session_id: uuid.UUID, request: Request,
                        ident: Identity = Depends(require_permission("security.manage")), db: Session = Depends(get_db)):
    _target(db, ident, user_id)
    s = db.get(UserSession, session_id)
    if not s or s.user_id != user_id:
        raise HTTPException(404)
    s.revoked_at = now()
    audit(db, "admin.session_revoke", request, ident.user_id, target=str(user_id), session=str(session_id))
    db.commit()
    return {"ok": True}


@router.delete("/users/{user_id}/sessions")
def revoke_all_user_sessions(user_id: uuid.UUID, request: Request,
                             ident: Identity = Depends(require_permission("security.manage")), db: Session = Depends(get_db)):
    _target(db, ident, user_id)
    n = db.execute(update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
                   .values(revoked_at=now())).rowcount
    audit(db, "admin.sessions_revoke_all", request, ident.user_id, target=str(user_id), count=n)
    db.commit()
    return {"revoked": n}


@router.post("/users/{user_id}/mfa/reset")
def reset_user_mfa(user_id: uuid.UUID, request: Request, bg: BackgroundTasks,
                   ident: Identity = Depends(require_super_admin), db: Session = Depends(get_db)):
    """For a user who lost their phone and recovery codes. Verify their identity out of band first."""
    from app.api.mfa import clear_mfa
    from app.services import email as mail

    u = _target(db, ident, user_id)
    if u.id == ident.user.id:
        raise HTTPException(400, "Use your account settings to change your own two-factor authentication.")
    clear_mfa(db, u)
    db.execute(update(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None)).values(revoked_at=now()))
    audit(db, "admin.mfa_reset", request, ident.user_id, target=str(user_id))
    db.commit()
    subj, txt = mail.render(db, "mfa_disabled", reason="reset by an administrator")
    bg.add_task(mail.send, u.email, subj, txt)
    bg.add_task(notify_in_new_session, "security", "Two-factor authentication reset by a super admin",
                "A super admin reset two-factor authentication for an account. See the audit log for details.")
    return {"ok": True}


# ------------------------------------------------------------------ IP rules
class IPRuleIn(BaseModel):
    target: str = Field(min_length=2, max_length=64)  # IP, CIDR, or a 64-hex pseudonymised IP hash from the audit log
    action: str = Field(pattern=r"^(block|allow)$")
    reason: str | None = Field(None, max_length=255)
    expires_in_hours: int | None = Field(None, ge=1, le=24 * 365)


def rule_view(r: IPRule) -> dict:
    return {"id": r.id, "target": str(r.cidr) if r.cidr is not None else None, "ip_hash": r.ip_hash, "action": r.action,
            "reason": r.reason, "expires_at": r.expires_at.isoformat() if r.expires_at else None,
            "created_at": r.created_at.isoformat(), "expired": bool(r.expires_at and r.expires_at <= now())}


@router.get("/ip-rules")
def list_ip_rules(request: Request, ident: Identity = Depends(require_permission("security.manage")), db: Session = Depends(get_db)):
    ip = client_ip(request)
    return {"rules": [rule_view(r) for r in db.execute(select(IPRule).order_by(IPRule.created_at.desc())).scalars()],
            "your_ip_hash": ip_hash(ip), "admin_ip_allowlist": settings_store.get(db, "security")["admin_ip_allowlist"]}


def _would_lock_out(db: Session, request: Request, extra: list[iprules.Rule] | None = None, drop: int | None = None) -> bool:
    ip = client_ip(request)
    current = [r for r in iprules._load(db) if r.id != drop] + (extra or [])
    decision = iprules.decide_from(current, ip, ip_hash(ip))
    if decision == "block":
        return True
    return bool(settings_store.get(db, "security")["admin_ip_allowlist"]) and decision != "allow"


@router.post("/ip-rules", status_code=201)
def add_ip_rule(body: IPRuleIn, request: Request, ident: Identity = Depends(require_permission("security.manage")),
                db: Session = Depends(get_db)):
    import ipaddress

    t = body.target.strip().lower()
    cidr = iph = None
    if re.fullmatch(r"[0-9a-f]{64}", t):
        iph = t
    else:
        try:
            cidr = iprules.parse_target(t)
        except ValueError as e:
            raise HTTPException(400, str(e) if "every address" in str(e) else "Enter an IP address, a CIDR range or an IP hash from the audit log.") from None
    expires = now() + timedelta(hours=body.expires_in_hours) if body.expires_in_hours else None
    probe = iprules.Rule(-1, ipaddress.ip_network(cidr) if cidr else None, iph, body.action, expires)
    if body.action == "block" and _would_lock_out(db, request, extra=[probe]):
        raise HTTPException(400, "This rule would block your own connection.")
    r = IPRule(cidr=cidr, ip_hash=iph, action=body.action, reason=body.reason, expires_at=expires, created_by=ident.user_id)
    db.add(r)
    audit(db, "admin.ip_rule_add", request, ident.user_id, rule_action=body.action, target=cidr or f"hash:{iph[:12]}",
          expires_in_hours=body.expires_in_hours)
    settings_store.after_commit_bump(db)
    db.commit()
    return rule_view(r)


@router.delete("/ip-rules/{rule_id}", status_code=204)
def delete_ip_rule(rule_id: int, request: Request, ident: Identity = Depends(require_permission("security.manage")),
                   db: Session = Depends(get_db)):
    r = db.get(IPRule, rule_id)
    if not r:
        return
    if r.action == "allow" and _would_lock_out(db, request, drop=r.id):
        raise HTTPException(400, "Removing this allow rule would lock you out of the admin area.")
    audit(db, "admin.ip_rule_delete", request, ident.user_id, rule=rule_id, rule_action=r.action)
    db.delete(r)
    settings_store.after_commit_bump(db)
    db.commit()
