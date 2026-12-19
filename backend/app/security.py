from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
import secrets
import unicodedata

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from starlette.requests import Request

from app.config import get_settings

# Argon2id; parameters sized for a 2-core box (~60 ms / hash, 64 MiB).
_ph = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1)


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    if not password_hash:
        # constant-ish work to avoid user enumeration via timing
        _ph.hash(password)
        return False
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def new_token(nbytes: int = 32) -> str:
    """High-entropy URL-safe token (256 bits by default)."""
    return secrets.token_urlsafe(nbytes)


def token_hash(token: str) -> str:
    """Keyed hash for storing bearer tokens/OTPs; a DB leak alone cannot be replayed."""
    return hmac.new(get_settings().secret.encode(), token.encode(), hashlib.sha256).hexdigest()


def constant_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def new_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def client_ip(request: Request) -> str:
    """Resolve the client IP. Forwarded headers are honoured only from trusted proxies."""
    s = get_settings()
    peer = request.client.host if request.client else "0.0.0.0"
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    if not any(peer_ip in n for n in s.trusted_networks):
        return peer
    if s.trust_cf_connecting_ip:
        cf = request.headers.get("cf-connecting-ip")
        if cf:
            try:
                return str(ipaddress.ip_address(cf.strip()))
            except ValueError:
                pass
    xff = request.headers.get("x-forwarded-for", "")
    # walk right-to-left, skipping trusted hops
    for hop in reversed([h.strip() for h in xff.split(",") if h.strip()]):
        try:
            ip = ipaddress.ip_address(hop)
        except ValueError:
            break
        if not any(ip in n for n in s.trusted_networks):
            return str(ip)
    return peer


def ip_hash(ip: str) -> str:
    """Pseudonymised IP for rate limiting/quotas; raw IPs are not persisted."""
    return token_hash("ip:" + ip)


_SAFE = re.compile(r"[^A-Za-z0-9._ -]+")


def sanitize_filename(name: str, default: str = "file") -> str:
    """Display-only name. Storage always uses random names."""
    name = unicodedata.normalize("NFKC", name or "").replace("\\", "/").split("/")[-1]
    name = _SAFE.sub("_", name).strip(" .")
    name = re.sub(r"_+", "_", name)
    if not name:
        name = default
    if len(name) > 120:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 110] + dot + ext[:9]) if dot else name[:120]
    return name


PASSWORD_MIN = 10


def password_problems(pw: str) -> list[str]:
    problems = []
    if len(pw) < PASSWORD_MIN:
        problems.append(f"Use at least {PASSWORD_MIN} characters.")
    if len(pw) > 256:
        problems.append("Password is too long.")
    if pw.lower() == pw or pw.upper() == pw or not any(c.isdigit() for c in pw):
        problems.append("Mix upper and lower case letters and at least one number.")
    return problems
