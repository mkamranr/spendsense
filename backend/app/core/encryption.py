"""Symmetric encryption for secrets at rest (e.g. LLM provider API keys)."""

from cryptography.fernet import Fernet

from app.core.config import get_settings


class EncryptionNotConfigured(RuntimeError):
    pass


def _fernet() -> Fernet:
    key = get_settings().encryption_key
    if not key:
        raise EncryptionNotConfigured("SPENDSENSE_ENCRYPTION_KEY is not set")
    return Fernet(key.encode())


def encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt_secret(ciphertext: str) -> str:
    return _fernet().decrypt(ciphertext.encode()).decode()
