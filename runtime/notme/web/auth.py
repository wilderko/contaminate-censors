"""Cryptographic authentication helpers for the `/socials` review web app.

- Password hashing via stdlib `hashlib.scrypt` (memory-hard, zero native dep issues)
- Constant-time comparisons (`hmac.compare_digest`)
- Optional TOTP 2FA (`pyotp`)
- Server-side sessions stored as SHA-256 hashes only
- Single-use short-lived magic links stored as SHA-256 hashes only
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets

import pyotp


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """Return `scrypt$N$r$p$salt_b64$dk_b64` password hash."""
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    salt_bytes = salt if salt is not None else secrets.token_bytes(16)
    n, r, p = 2**14, 8, 1
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt_bytes, n=n, r=r, p=p, dklen=32)
    return (
        f"scrypt${n}${r}${p}$"
        f"{base64.urlsafe_b64encode(salt_bytes).decode('ascii')}$"
        f"{base64.urlsafe_b64encode(dk).decode('ascii')}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash in constant time."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.strip().split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = base64.urlsafe_b64decode(parts[4].encode("ascii"))
        expected = base64.urlsafe_b64decode(parts[5].encode("ascii"))
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def verify_totp(code: str, secret: str) -> bool:
    if not secret:
        return True
    cleaned = (code or "").strip().replace(" ", "")
    if not cleaned.isdigit():
        return False
    return bool(pyotp.TOTP(secret.strip()).verify(cleaned, valid_window=1))


def sha256_token(raw_token: str) -> str:
    return hashlib.sha256((raw_token or "").encode("utf-8")).hexdigest()


def generate_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def env_password_hash() -> str:
    return os.environ.get("NOTME_ADMIN_PASSWORD_HASH", "").strip()


def env_totp_secret() -> str:
    return os.environ.get("NOTME_ADMIN_TOTP_SECRET", "").strip()
