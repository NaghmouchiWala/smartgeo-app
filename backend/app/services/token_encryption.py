from __future__ import annotations

import base64
import hashlib
import os
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.services.env import is_prod_env
from app.services.utils import get_logger


logger = get_logger(__name__)

_DEV_FALLBACK_WARNED = False


def _derive_fernet_key_from_jwt_secret(jwt_secret: str) -> bytes:
    digest = hashlib.sha256(jwt_secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _resolve_encryption_key() -> bytes:
    global _DEV_FALLBACK_WARNED

    configured = (os.getenv("TOKEN_ENCRYPTION_KEY", "") or "").strip()
    if configured:
        return configured.encode("utf-8")

    if is_prod_env():
        raise RuntimeError("TOKEN_ENCRYPTION_KEY must be set when ENV=production")

    jwt_secret = (os.getenv("JWT_SECRET_KEY", "") or "").strip()
    if not jwt_secret:
        raise RuntimeError("JWT_SECRET_KEY is required to derive development fallback encryption key")

    if not _DEV_FALLBACK_WARNED:
        logger.warning(
            "TOKEN_ENCRYPTION_KEY is not set; using deterministic development fallback derived from JWT_SECRET_KEY. "
            "Never use this fallback in production."
        )
        _DEV_FALLBACK_WARNED = True
    return _derive_fernet_key_from_jwt_secret(jwt_secret)


@lru_cache(maxsize=1)
def _get_fernet() -> Fernet:
    key = _resolve_encryption_key()
    try:
        return Fernet(key)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("Invalid TOKEN_ENCRYPTION_KEY format for Fernet") from exc


def encrypt_token(plaintext: str) -> str:
    if not isinstance(plaintext, str) or not plaintext:
        raise ValueError("plaintext must be a non-empty string")
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_token(ciphertext: str) -> str:
    if not isinstance(ciphertext, str) or not ciphertext:
        raise ValueError("ciphertext must be a non-empty string")
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Invalid encrypted token payload") from exc

