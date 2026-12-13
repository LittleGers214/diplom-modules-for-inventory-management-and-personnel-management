from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import CurrentUser, Database, directory_service
from app.db.models.directory import (
    AdmissionType,
    AssetCategory,
    CategoryAdmissionRule,
    Department,
    Employee,
    Location,
)
from app.schemas.common import ListQuery, Page
from app.schemas.directory import (
    AdmissionTypeCreate,
    AdmissionTypePatch,
    AdmissionTypeResponse,
    AssetCategoryCreate,
    AssetCategoryPatch,
    AssetCategoryResponse,
    CategoryAdmissionRuleCreate,
    CategoryAdmissionRulePatch,
    CategoryAdmissionRuleResponse,
    DepartmentCreate,
    DepartmentPatch,
    DepartmentResponse,
    EmployeeCreate,
    EmployeePatch,
    EmployeeResponse,
    LocationCreate,
    LocationPatch,
    LocationResponse,
)
from app.schemas.employee_profile import EmployeeProfile
from app.services.directory import DirectoryService
from app.services.employee_profile import EmployeeProfileService

router = APIRouter(tags=["Справочники"])
Service = Annotated[DirectoryService, Depends(directory_service)]


@router.get(
    "/departments",
    response_model=Page[DepartmentResponse],
    summary="Список departments",
)
async def list_departments(
    service: Service, query: Annotated[ListQuery, Query()]
) -> Page[DepartmentResponse]:
    rows, total = await service.list(Department, query)
    return Page(
        items=[DepartmentResponse.model_validate(row) for row in rows],
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


@router.get(
    "/departments/{record_id}",
    response_model=DepartmentResponse,
    summary="Карточка departments",
)
async def get_departments(record_id: UUID, service: Service) -> DepartmentResponse:
    return DepartmentResponse.model_validate(await service.get(Department, record_id))


@router.post(
    "/departments",
    response_model=DepartmentResponse,
    status_code=201,
    summary="Создать departments",
)
async def create_departments(
    data: DepartmentCreate, service: Service
) -> DepartmentResponse:
    return DepartmentResponse.model_validate(await service.create(Department, data))


@router.patch(
    "/departments/{record_id}",
    response_model=DepartmentResponse,
    summary="Изменить или архивировать departments",
)
async def patch_departments(
    record_id: UUID, data: DepartmentPatch, service: Service
) -> DepartmentResponse:
    return DepartmentResponse.model_validate(
        await service.update(Department, record_id, data)
    )


@router.get(
    "/locations", response_model=Page[LocationResponse], summary="Список locations"
)
async def list_locations(
    service: Service, query: Annotated[ListQuery, Query()]
) -> Page[LocationResponse]:
    rows, total = await service.list(Location, query)
    return Page(
        items=[LocationResponse.model_validate(row) for row in rows],
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


@router.get(
    "/locations/{record_id}",
    response_model=LocationResponse,
    summary="Карточка locations",
)
async def get_locations(record_id: UUID, service: Service) -> LocationResponse:
    return LocationResponse.model_validate(await service.get(Location, record_id))


@router.post(
    "/locations",
    response_model=LocationResponse,
    status_code=201,
    summary="Создать locations",
)
async def create_locations(data: LocationCreate, service: Service) -> LocationResponse:
    return LocationResponse.model_validate(await service.create(Location, data))


@router.patch(
    "/locations/{record_id}",
    response_model=LocationResponse,
    summary="Изменить или архивировать locations",
)
async def patch_locations(
    record_id: UUID, data: LocationPatch, service: Service
) -> LocationResponse:
    return LocationResponse.model_validate(
        await service.update(Location, record_id, data)
    )


@router.get(
    "/employees", response_model=Page[EmployeeResponse], summary="Список employees"
)
async def list_employees(
    service: Service, query: Annotated[ListQuery, Query()]
) -> Page[EmployeeResponse]:
    rows, total = await service.list(Employee, query)
    return Page(
        items=[EmployeeResponse.model_validate(row) for row in rows],
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


@router.get(
    "/employees/{record_id}",
    response_model=EmployeeResponse,
    summary="Карточка employees",
)
async def get_employees(record_id: UUID, service: Service) -> EmployeeResponse:
    return EmployeeResponse.model_validate(await service.get(Employee, record_id))


@router.post(
    "/employees",
    response_model=EmployeeResponse,
    status_code=201,
    summary="Создать employees",
)
async def create_employees(data: EmployeeCreate, service: Service) -> EmployeeResponse:
    return EmployeeResponse.model_validate(await service.create(Employee, data))


@router.patch(
    "/employees/{record_id}",
    response_model=EmployeeResponse,
    summary="Изменить или архивировать employees",
)
async def patch_employees(
    record_id: UUID, data: EmployeePatch, service: Service
) -> EmployeeResponse:
    return EmployeeResponse.model_validate(
        await service.update(Employee, record_id, data)
    )


@router.get(
    "/asset-categories",
    response_model=Page[AssetCategoryResponse],
    summary="Список asset-categories",
)
async def list_asset_categories(
    service: Service, query: Annotated[ListQuery, Query()]
) -> Page[AssetCategoryResponse]:
    rows, total = await service.list(AssetCategory, query)
    return Page(
        items=[AssetCategoryResponse.model_validate(row) for row in rows],
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


@router.get(
    "/asset-categories/{record_id}",
    response_model=AssetCategoryResponse,
    summary="Карточка asset-categories",
)
async def get_asset_categories(
    record_id: UUID, service: Service
) -> AssetCategoryResponse:
    return AssetCategoryResponse.model_validate(
        await service.get(AssetCategory, record_id)
    )


@router.post(
    "/asset-categories",
    response_model=AssetCategoryResponse,
    status_code=201,
    summary="Создать asset-categories",
)
async def create_asset_categories(
    data: AssetCategoryCreate, service: Service
) -> AssetCategoryResponse:
    return AssetCategoryResponse.model_validate(
        await service.create(AssetCategory, data)
    )


@router.patch(
    "/asset-categories/{record_id}",
    response_model=AssetCategoryResponse,
    summary="Изменить или архивировать asset-categories",
)
async def patch_asset_categories(
    record_id: UUID, data: AssetCategoryPatch, service: Service
) -> AssetCategoryResponse:
    return AssetCategoryResponse.model_validate(
        await service.update(AssetCategory, record_id, data)
    )


@router.get(
    "/admission-types",
    response_model=Page[AdmissionTypeResponse],
    summary="Список admission-types",
)
async def list_admission_types(
    service: Service, query: Annotated[ListQuery, Query()]
) -> Page[AdmissionTypeResponse]:
    rows, total = await service.list(AdmissionType, query)
    return Page(
        items=[AdmissionTypeResponse.model_validate(row) for row in rows],
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


@router.get(
    "/admission-types/{record_id}",
    response_model=AdmissionTypeResponse,
    summary="Карточка admission-types",
)
async def get_admission_types(
    record_id: UUID, service: Service
) -> AdmissionTypeResponse:
    return AdmissionTypeResponse.model_validate(
        await service.get(AdmissionType, record_id)
    )


@router.post(
    "/admission-types",
    response_model=AdmissionTypeResponse,
    status_code=201,
    summary="Создать admission-types",
)
async def create_admission_types(
    data: AdmissionTypeCreate, service: Service
) -> AdmissionTypeResponse:
    return AdmissionTypeResponse.model_validate(
        await service.create(AdmissionType, data)
    )


@router.patch(
    "/admission-types/{record_id}",
    response_model=AdmissionTypeResponse,
    summary="Изменить или архивировать admission-types",
)
async def patch_admission_types(
    record_id: UUID, data: AdmissionTypePatch, service: Service
) -> AdmissionTypeResponse:
    return AdmissionTypeResponse.model_validate(
        await service.update(AdmissionType, record_id, data)
    )


@router.get(
    "/category-admission-rules",
    response_model=Page[CategoryAdmissionRuleResponse],
    summary="Список category-admission-rules",
)
async def list_category_admission_rules(
    service: Service, query: Annotated[ListQuery, Query()]
) -> Page[CategoryAdmissionRuleResponse]:
    rows, total = await service.list(CategoryAdmissionRule, query)
    return Page(
        items=[CategoryAdmissionRuleResponse.model_validate(row) for row in rows],
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


@router.get(
    "/category-admission-rules/{record_id}",
    response_model=CategoryAdmissionRuleResponse,
    summary="Карточка category-admission-rules",
)
async def get_category_admission_rules(
    record_id: UUID, service: Service
) -> CategoryAdmissionRuleResponse:
    return CategoryAdmissionRuleResponse.model_validate(
        await service.get(CategoryAdmissionRule, record_id)
    )


@router.post(
    "/category-admission-rules",
    response_model=CategoryAdmissionRuleResponse,
    status_code=201,
    summary="Создать category-admission-rules",
)
async def create_category_admission_rules(
    data: CategoryAdmissionRuleCreate, service: Service
) -> CategoryAdmissionRuleResponse:
    return CategoryAdmissionRuleResponse.model_validate(
        await service.create(CategoryAdmissionRule, data)
    )


@router.patch(
    "/category-admission-rules/{record_id}",
    response_model=CategoryAdmissionRuleResponse,
    summary="Изменить или архивировать category-admission-rules",
)
async def patch_category_admission_rules(
    record_id: UUID, data: CategoryAdmissionRulePatch, service: Service
) -> CategoryAdmissionRuleResponse:
    return CategoryAdmissionRuleResponse.model_validate(
        await service.update(CategoryAdmissionRule, record_id, data)
    )


@router.get(
    "/employees/{record_id}/profile",
    response_model=EmployeeProfile,
    summary="Анкета сотрудника: обучение, результаты, допуски и готовность",
)
async def employee_profile(
    record_id: UUID, request: Request, session: Database, principal: CurrentUser
) -> EmployeeProfile:
    return await EmployeeProfileService(session, principal, request.state.trace_id).get(
        record_id
    )
