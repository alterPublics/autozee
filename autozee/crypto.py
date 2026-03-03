"""Encrypt/decrypt credentials for safe transit through Redis."""

from __future__ import annotations

import base64
import json
import os

from cryptography.fernet import Fernet

from autozee.config import settings


def _get_fernet() -> Fernet:
    key = settings.credential_encryption_key
    if not key:
        # Fallback: derive a key from a random seed stored in-memory.
        # This works only when api and worker share the same process or
        # the env var is set identically for both.  For production, always
        # set CREDENTIAL_ENCRYPTION_KEY in .env.
        key = base64.urlsafe_b64encode(os.urandom(32)).decode()
    # Fernet expects a url-safe base64-encoded 32-byte key
    return Fernet(key.encode() if isinstance(key, str) else key)


# Module-level instance — created once when the key is available.
_fernet: Fernet | None = None


def _ensure_fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        _fernet = _get_fernet()
    return _fernet


def encrypt_credentials(credentials: dict[str, str]) -> str:
    """Encrypt credentials dict → base64 token string."""
    f = _ensure_fernet()
    payload = json.dumps(credentials).encode()
    return f.encrypt(payload).decode()


def decrypt_credentials(token: str) -> dict[str, str]:
    """Decrypt base64 token string → credentials dict."""
    f = _ensure_fernet()
    payload = f.decrypt(token.encode())
    return json.loads(payload)
