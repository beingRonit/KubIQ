"""Encryption helpers for Gmail OAuth tokens at rest.

Only ciphertext is written to SQLite. Plaintext tokens never appear in logs,
API responses, or error messages.
"""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


class TokenStorageError(RuntimeError):
    """Raised when a token cannot be encrypted or decrypted; never includes secrets."""


def _fernet(key_material: str | None) -> Fernet:
    if not key_material:
        raise TokenStorageError("token encryption is not configured")
    digest = hashlib.sha256(key_material.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_token(plaintext: str, key_material: str | None) -> str:
    if not isinstance(plaintext, str) or not plaintext:
        raise TokenStorageError("refusing to encrypt an empty token")
    return _fernet(key_material).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_token(ciphertext: str | None, key_material: str | None) -> str:
    if not ciphertext:
        raise TokenStorageError("no stored token is available")
    try:
        return _fernet(key_material).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        raise TokenStorageError("stored token could not be decrypted") from None
