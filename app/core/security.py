import hashlib
import secrets

from pwdlib import PasswordHash


def hash_password(password: str) -> str:
    return PasswordHash.recommended().hash(password)


def verify_password(password: str, encoded: str) -> bool:
    return PasswordHash.recommended().verify(password, encoded)


def random_token() -> str:
    return secrets.token_urlsafe(32)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()
