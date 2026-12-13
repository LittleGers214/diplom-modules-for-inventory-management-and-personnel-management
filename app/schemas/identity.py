from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.core.permissions import RoleName
from app.schemas.common import Input, Record


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    login: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=1024)


class PasswordInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: SecretStr = Field(min_length=12, max_length=1024)


class PasswordChange(PasswordInput):
    current_password: SecretStr = Field(min_length=1, max_length=1024)


class UserCreate(PasswordInput):
    login: str = Field(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_.@-]+$")
    roles: list[RoleName] = Field(min_length=1, max_length=10)
    scope: Literal["own", "departments", "organization"] = "own"
    department_ids: list[UUID] = Field(default_factory=list, max_length=1000)

    @field_validator("login")
    @classmethod
    def normalize_login(cls, value: str) -> str:
        return value.lower()


class UserPatch(Input):
    version: int = Field(ge=1)
    is_active: bool | None = None
    roles: list[RoleName] | None = Field(default=None, min_length=1, max_length=10)
    scope: Literal["own", "departments", "organization"] | None = None
    department_ids: list[UUID] | None = Field(default=None, max_length=1000)


class UserResponse(Record):
    login: str
    must_change_password: bool
    scope: str
    roles: list[str]
    department_ids: list[UUID]


class Me(BaseModel):
    portrait_key: str | None = None
    id: UUID
    login: str
    roles: list[str]
    permissions: list[str]
    scope: str
    department_ids: list[UUID]
    employee_id: UUID | None
    must_change_password: bool


class LoginResponse(BaseModel):
    csrf_token: str
    must_change_password: bool
