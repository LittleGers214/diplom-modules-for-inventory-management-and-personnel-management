from datetime import datetime
from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Text = Annotated[str, Field(min_length=1, max_length=200)]
Code = Annotated[str, Field(min_length=1, max_length=50)]
Password = Annotated[str, Field(min_length=12, max_length=1024)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Record(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    created_at: datetime
    updated_at: datetime
    version: int
    is_active: bool


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class ListQuery(Input):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    q: str = Field(default="", max_length=200)
    sort: Literal["created_at", "-created_at", "name", "-name"] = "created_at"
    is_active: bool | None = None
    department_id: UUID | None = None
    category_id: UUID | None = None
    admission_type_id: UUID | None = None


class ErrorResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "code": "version_conflict",
                "message": "Перечитайте запись",
                "field_errors": {},
                "trace_id": "00000000-0000-4000-8000-000000000000",
            }
        }
    )
    code: str
    message: str
    field_errors: dict[str, str] = Field(default_factory=dict)
    trace_id: str


class Health(BaseModel):
    status: str
