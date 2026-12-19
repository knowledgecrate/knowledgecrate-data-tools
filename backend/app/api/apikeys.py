"""Personal API keys for the jobs API (Account → API keys).

Managed only from a signed-in browser session: these endpoints are outside deps.API_PATHS, so an
API key can never create, list or revoke keys. The key is shown once; only a keyed hash is stored.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import audit
from app.db import get_db
from app.deps import API_KEY_PREFIX, Identity, require_verified
from app.models import ApiKey, Job
from app.security import new_token, token_hash
from app.services import plans, quota, settings_store
from app.services.ratelimit import rate_limit

router = APIRouter(prefix="/api/v1/account/api-keys", tags=["api-keys"])
MAX_ACTIVE_KEYS = 5


def key_view(k: ApiKey, jobs_today: int = 0) -> dict:
    return {"id": str(k.id), "name": k.name, "prefix": k.prefix, "created_at": k.created_at.isoformat(),
            "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
            "revoked_at": k.revoked_at.isoformat() if k.revoked_at else None, "jobs_today": jobs_today}


@router.get("")
def list_keys(ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    ent = plans.entitlements(db, ident.user)
    keys = db.execute(select(ApiKey).where(ApiKey.user_id == ident.user.id).order_by(ApiKey.created_at.desc())).scalars().all()
    start = datetime.combine(quota.today(), datetime.min.time(), tzinfo=quota.ZoneInfo(quota.get_settings().timezone))
    counts = dict(db.execute(select(Job.api_key_id, func.count()).where(Job.user_id == ident.user.id, Job.api_key_id.is_not(None),
                                                                      Job.created_at >= start).group_by(Job.api_key_id)).all())
    return {"keys": [key_view(k, counts.get(k.id, 0)) for k in keys],
            "enabled": bool(settings_store.get(db, "api").get("enabled", True)),
            "api_limit": ent["api_daily_jobs"],
            "api_remaining": quota.remaining(db, ident.user.id, None, ident.ip_hash, ent["api_daily_jobs"], True),
            "max_keys": MAX_ACTIVE_KEYS}


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@router.post("", status_code=201, dependencies=[Depends(rate_limit("apikey-create", 10, 3600, fail_open=False))])
def create_key(body: KeyIn, request: Request, bg: BackgroundTasks, ident: Identity = Depends(require_verified),
               db: Session = Depends(get_db)):
    if not settings_store.get(db, "api").get("enabled", True):
        raise HTTPException(403, "The KnowledgeCrate API is turned off at the moment.")
    if plans.entitlements(db, ident.user)["api_daily_jobs"] <= 0:
        raise HTTPException(403, "Your plan does not include API access.")
    active = db.scalar(select(func.count()).select_from(ApiKey).where(ApiKey.user_id == ident.user.id, ApiKey.revoked_at.is_(None)))
    if active >= MAX_ACTIVE_KEYS:
        raise HTTPException(409, f"You can have at most {MAX_ACTIVE_KEYS} active keys. Revoke one first.")
    name = " ".join(body.name.split())[:60]
    if not name:
        raise HTTPException(400, "Give the key a name.")
    secret = API_KEY_PREFIX + new_token()
    k = ApiKey(user_id=ident.user.id, name=name, prefix=secret[:11], token_hash=token_hash(secret))
    db.add(k)
    db.flush()
    audit(db, "user.api_key_create", request, ident.user.id, key=str(k.id))
    db.commit()
    from app.services import email as mail

    subj, txt = mail.render(db, "api_key_created", name=name, prefix=k.prefix)
    bg.add_task(mail.send, ident.user.email, subj, txt)
    return {"key": secret, "api_key": key_view(k)}


@router.delete("/{key_id}")
def revoke_key(key_id: str, request: Request, ident: Identity = Depends(require_verified), db: Session = Depends(get_db)):
    try:
        kid = uuid.UUID(key_id)
    except ValueError:
        raise HTTPException(404, "Key not found.") from None
    k = db.get(ApiKey, kid)
    if not k or k.user_id != ident.user.id:
        raise HTTPException(404, "Key not found.")
    if not k.revoked_at:
        k.revoked_at = datetime.now(timezone.utc)
        audit(db, "user.api_key_revoke", request, ident.user.id, key=str(k.id))
        db.commit()
    return key_view(k)
