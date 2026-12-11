"""Encryption for secrets stored in the database (OAuth tokens).

Fernet (AES-128-CBC + HMAC-SHA256) with the key from TOKEN_ENCRYPTION_KEY. The
database only ever holds ciphertext; a copied database without the key is useless.
"""

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings
from app.core.errors import AppError


class EncryptionKeyError(AppError):
    status_code = 503


class DecryptError(AppError):
    status_code = 409


def _fernet() -> Fernet:
    key = get_settings().token_encryption_key
    if key is None or not key.get_secret_value():
        raise EncryptionKeyError("TOKEN_ENCRYPTION_KEY is missing in .env")
    try:
        return Fernet(key.get_secret_value().encode())
    except ValueError as e:
        raise EncryptionKeyError(
            "TOKEN_ENCRYPTION_KEY in .env is not a valid key; generate one as .env.example shows"
        ) from e


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as e:
        # The key was changed, or the data was tampered with. Never include the value.
        raise DecryptError("The saved Gmail connection cannot be read; connect Gmail again") from e
