"""RFC 6238 TOTP (SHA-1, 6 digits, 30 s), compatible with common authenticator apps."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP = 30
DIGITS = 6


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret_b32: str, counter: int, digits: int = DIGITS, digest=hashlib.sha1) -> str:
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8), casefold=True)
    mac = hmac.new(key, struct.pack(">Q", counter), digest).digest()
    off = mac[-1] & 0x0F
    val = (struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return f"{val:0{digits}d}"


def code_at(secret_b32: str, t: float, digits: int = DIGITS, digest=hashlib.sha1) -> str:
    return _code(secret_b32, int(t // STEP), digits, digest)


def verify(secret_b32: str, code: str, last_step: int | None, now: float | None = None, window: int = 1) -> int | None:
    """Return the matched time step, or None. Steps at or before last_step are refused (no replay)."""
    code = code.strip().replace(" ", "")
    if len(code) != DIGITS or not code.isdigit():
        return None
    cur = int((now if now is not None else time.time()) // STEP)
    for step in range(cur - window, cur + window + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(_code(secret_b32, step), code):
            return step
    return None


def otpauth_uri(secret_b32: str, account: str, issuer: str = "KnowledgeCrate") -> str:
    label = quote(f"{issuer}:{account}")
    return f"otpauth://totp/{label}?secret={secret_b32}&issuer={quote(issuer)}&algorithm=SHA1&digits={DIGITS}&period={STEP}"


def qr_svg(uri: str) -> str:
    import segno

    import io
    buf = io.BytesIO()
    segno.make(uri, error="m").save(buf, kind="svg", scale=5, border=2, dark="#06060b", light="#ffffff", xmldecl=False)
    return buf.getvalue().decode()
