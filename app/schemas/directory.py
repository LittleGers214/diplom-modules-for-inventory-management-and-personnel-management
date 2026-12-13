from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from app.schemas.common import Code, Input, Record, Text


class DepartmentCreate(Input):
    code: Code
    name: Text
    parent_id: UUID | None = None


class DepartmentPatch(Input):
    version: int = Field(ge=1)
    is_active: bool | None = None
    code: Code | None = None
    name: Text | None = None
    parent_id: UUID | None = None


class DepartmentResponse(Record):
    code: Code
    name: Text
    parent_id: UUID | None


class LocationCreate(Input):
    code: Code
    name: Text
    department_id: UUID


class LocationPatch(Input):
    version: int = Field(ge=1)
    is_active: bool | None = None
    code: Code | None = None
    name: Text | None = None
    department_id: UUID | None = None


class LocationResponse(Record):
    code: Code
    name: Text
    department_id: UUID


class EmployeeCreate(Input):
    portrait_key: Literal["portrait_01", "portrait_02"] | None = None
    personnel_number: Code
    full_name: Text
    position: Text
    department_id: UUID
    user_id: UUID | None = None


class EmployeePatch(Input):
    portrait_key: Literal["portrait_01", "portrait_02"] | None = None
    version: int = Field(ge=1)
    is_active: bool | None = None
    personnel_number: Code | None = None
    full_name: Text | None = None
    position: Text | None = None
    department_id: UUID | None = None
    user_id: UUID | None = None


class EmployeeResponse(Record):
    portrait_key: Literal["portrait_01", "portrait_02"] | None = None
    personnel_number: Code
    full_name: Text
    position: Text
    department_id: UUID
    user_id: UUID | None


class AssetCategoryCreate(Input):
    name: Text
    description: str = Field(default="", max_length=2000)


class AssetCategoryPatch(Input):
    version: int = Field(ge=1)
    is_active: bool | None = None
    name: Text | None = None
    description: str | None = Field(default=None, max_length=2000)


class AssetCategoryResponse(Record):
    name: Text
    description: str


class AdmissionTypeCreate(Input):
    name: Text
    description: str = Field(default="", max_length=2000)
    basis_number: str = Field(default="", max_length=100)
    basis_date: str = Field(default="", max_length=10)
    basis_issuer: str = Field(default="", max_length=300)
    document_url: str = Field(default="", max_length=1000)

    @field_validator("document_url")
    @classmethod
    def safe_document_url(cls, value: str) -> str:
        if value and not value.startswith(("https://", "http://")):
            raise ValueError("Ссылка должна использовать HTTP или HTTPS")
        return value


class AdmissionTypePatch(Input):
    version: int = Field(ge=1)
    is_active: bool | None = None
    name: Text | None = None
    description: str | None = Field(default=None, max_length=2000)
    basis_number: str | None = Field(default=None, max_length=100)
    basis_date: str | None = Field(default=None, max_length=10)
    basis_issuer: str | None = Field(default=None, max_length=300)
    document_url: str | None = Field(default=None, max_length=1000)

    @field_validator("document_url")
    @classmethod
    def safe_document_url(cls, value: str | None) -> str | None:
        if value and not value.startswith(("https://", "http://")):
            raise ValueError("Ссылка должна использовать HTTP или HTTPS")
        return value


class AdmissionTypeResponse(Record):
    name: Text
    description: str
    basis_number: str
    basis_date: str
    basis_issuer: str
    document_url: str


class CategoryAdmissionRuleCreate(Input):
    category_id: UUID
    admission_type_id: UUID


class CategoryAdmissionRulePatch(Input):
    version: int = Field(ge=1)
    is_active: bool | None = None
    category_id: UUID | None = None
    admission_type_id: UUID | None = None


class CategoryAdmissionRuleResponse(Record):
    category_id: UUID
    admission_type_id: UUID
