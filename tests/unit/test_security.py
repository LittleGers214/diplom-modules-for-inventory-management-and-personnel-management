from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.permissions import RoleName, permissions
from app.core.security import digest, hash_password, random_token, verify_password


def test_argon2id_random_salt():
    password = str(uuid4())
    first, second = hash_password(password), hash_password(password)
    assert first.startswith("$argon2id$") and first != second
    assert verify_password(password, first)
    assert not verify_password("invalid", first)


def test_tokens_and_permissions():
    token = random_token()
    assert len(token) >= 43 and token != random_token()
    assert token not in digest(token)
    assert len(RoleName) == 10
    assert "workflow.decide" not in permissions(frozenset({RoleName.ADMIN}))
    assert "workflow.decide" in permissions(frozenset({RoleName.APPROVER}))
    assert "inventory.observe" in permissions(frozenset({RoleName.INVENTORY_AUDITOR}))
    assert "inventory.observe" not in permissions(frozenset({RoleName.AUDITOR}))


def test_production_origins():
    with pytest.raises(ValidationError):
        Settings(
            database_url="postgresql+psycopg://unused",
            allowed_origins=["http://localhost"],
            local_test_mode=False,
            _env_file=None,
        )
    with pytest.raises(ValidationError):
        Settings(database_url="sqlite://")
    with pytest.raises(ValidationError):
        Settings(database_url="postgresql+psycopg://unused", allowed_origins=["*"])
