from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from app.core.exceptions import DomainError


class RoleName(StrEnum):
    ADMIN = "administrator"
    EMPLOYEE = "employee"
    ASSET_MANAGER = "asset_manager"
    COMMISSION_MEMBER = "commission_member"
    COMMISSION_CHAIR = "commission_chair"
    EVENT_COORDINATOR = "event_coordinator"
    APPROVER = "approver"
    MANAGER = "manager"
    AUDITOR = "auditor"
    INVENTORY_AUDITOR = "inventory_auditor"


def permissions(roles: frozenset[str]) -> frozenset[str]:
    grants: dict[str, set[str]] = {
        RoleName.ADMIN: {
            "users.manage",
            "directory.read",
            "directory.write",
            "audit.read",
            "assets.read",
            "transfers.read",
            "analytics.read",
            "readiness.read",
            "readiness.manage",
        },
        RoleName.EMPLOYEE: {
            "directory.read",
            "assets.own",
            "events.enroll",
            "transfers.receive",
            "transfers.read",
            "readiness.read",
        },
        RoleName.ASSET_MANAGER: {
            "directory.read",
            "assets.read",
            "assets.manage",
            "assets.labels",
            "transfers.manage",
            "transfers.read",
        },
        RoleName.COMMISSION_MEMBER: {"directory.read", "inventory.observe"},
        RoleName.COMMISSION_CHAIR: {
            "directory.read",
            "assets.read",
            "inventory.manage",
            "analytics.read",
        },
        RoleName.INVENTORY_AUDITOR: {
            "directory.read",
            "assets.read",
            "inventory.observe",
        },
        RoleName.EVENT_COORDINATOR: {
            "directory.read",
            "events.manage",
            "events.enroll",
            "admissions.manage",
            "readiness.read",
            "readiness.manage",
        },
        RoleName.APPROVER: {
            "directory.read",
            "workflow.decide",
            "inventory.approve",
        },
        RoleName.MANAGER: {
            "directory.read",
            "assets.read",
            "analytics.read",
            "transfers.read",
            "readiness.read",
        },
        RoleName.AUDITOR: {
            "directory.read",
            "assets.read",
            "audit.read",
            "history.read",
        },
    }
    return frozenset(p for role in roles for p in grants.get(role, set()))


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    login: str
    roles: frozenset[str]
    scope: str
    departments: frozenset[UUID]
    employee_id: UUID | None
    own_department_id: UUID | None
    must_change_password: bool
    session_hash: str
    csrf_hash: str
    portrait_key: str | None = None

    def require(self, permission: str) -> None:
        if permission not in permissions(self.roles):
            raise DomainError("forbidden", "Недостаточно полномочий", 403)
