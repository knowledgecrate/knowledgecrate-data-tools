"""Authenticated encryption for small secrets stored in PostgreSQL (TOTP seeds, SMTP password).

AES-256-GCM with a key derived from KC_SECRET_KEY via HKDF and a per-purpose label, so a
database dump alone does not reveal these values. Rotating KC_SECRET_KEY invalidates them
(users re-enrol MFA; the SMTP password is re-entered).
"""
from __future__ import annotations

import base64
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import get_settings


def _key(purpose: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"knowledgecrate/v1", info=purpose.encode()).derive(
        get_settings().secret.encode()
    )


def encrypt(plaintext: str, purpose: str) -> str:
    nonce = os.urandom(12)
    ct = AESGCM(_key(purpose)).encrypt(nonce, plaintext.encode(), purpose.encode())
    return "v1:" + base64.urlsafe_b64encode(nonce + ct).decode()


def decrypt(token: str, purpose: str) -> str:
    if not token.startswith("v1:"):
        raise ValueError("unknown ciphertext version")
    raw = base64.urlsafe_b64decode(token[3:])
    return AESGCM(_key(purpose)).decrypt(raw[:12], raw[12:], purpose.encode()).decode()
