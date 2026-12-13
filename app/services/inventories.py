import hashlib
import json
import os
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from typing import cast
from uuid import UUID, uuid4
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image, ImageOps, UnidentifiedImageError
from reportlab.lib import colors  # type: ignore[import-untyped]
from reportlab.lib.pagesizes import A4, landscape  # type: ignore[import-untyped]
from reportlab.lib.styles import getSampleStyleSheet  # type: ignore[import-untyped]
from reportlab.lib.units import mm  # type: ignore[import-untyped]
from reportlab.pdfbase import pdfmetrics  # type: ignore[import-untyped]
from reportlab.pdfbase.ttfonts import TTFont  # type: ignore[import-untyped]
from reportlab.platypus import (  # type: ignore[import-untyped]
    Image as ReportImage,
)
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DomainError
from app.core.permissions import Principal, permissions
from app.db.base import utcnow
from app.db.models.assets import Asset
from app.db.models.directory import Department, Employee, Location
from app.db.models.identity import User, UserRole
from app.db.models.inventories import (
    Inventory,
    InventoryDepartment,
    InventoryDiscrepancy,
    InventoryLocation,
    InventoryObservation,
    InventoryObservationPhoto,
    InventoryParticipant,
    InventoryReport,
    InventorySnapshot,
)
from app.repositories.inventories import InventoryRepository
from app.schemas.inventories import InventoryCreate, ObservationCreate
from app.services.audit import record

RESULT_MESSAGES = {
    "found": "Объект найден в области проверки",
    "duplicate": "Повторное сканирование в том же месте",
    "outside_scope": "Объект находится вне области проверки",
    "unknown": "Корректная метка отсутствует в реестре",
    "inactive": "Найден списанный или аннулированный объект",
    "location_conflict": "Объект ранее отмечен в другом месте",
}

DISCREPANCY_LABELS = {
    "D01": "Объект не найден при проверке",
    "D02": "Объект находится вне области проверки",
    "D03": "Метка отсутствует в реестре",
    "D04": "Фактическое место отличается от учётного",
    "D05": "Фактический ответственный отличается от учётного",
    "D06": "Выявлено повреждение или иное состояние",
    "D07": "Обнаружен списанный или неактивный объект",
    "D08": "Объект отмечен в нескольких местах",
    "D09": "Фактические сведения заполнены не полностью",
}

ASSET_STATUS_LABELS = {
    "stored": "На хранении",
    "issued": "Выдано",
    "repair": "В ремонте",
    "written_off": "Списано",
}

CONDITION_LABELS = {"ok": "Исправно", "damaged": "Повреждено", "other": "Иное"}


def _font_path() -> Path | None:
    for path in (
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ):
        if path.exists():
            return path
    return None


class InventoryService:
    def __init__(
        self,
        session: AsyncSession,
        principal: Principal,
        trace_id: str,
        timezone: str = "Asia/Yekaterinburg",
        photo_storage: Path = Path("data/inventory-photos"),
        photo_max_bytes: int = 2 * 1024 * 1024,
    ) -> None:
        self.session = session
        self.principal = principal
        self.trace_id = trace_id
        self.timezone = timezone
        self.photo_storage = photo_storage
        self.photo_max_bytes = photo_max_bytes
        self.repo = InventoryRepository(session)

    def require_access(self) -> None:
        if not permissions(self.principal.roles).intersection(
            {
                "inventory.manage",
                "inventory.observe",
                "inventory.approve",
                "analytics.read",
            }
        ):
            raise DomainError("forbidden", "Недостаточно полномочий", 403)

    async def create(self, data: InventoryCreate) -> Inventory:
        self.principal.require("inventory.manage")
        if data.ends_on < data.starts_on:
            raise DomainError("invalid_period", "Дата окончания раньше начала", 422)
        department_ids = list(dict.fromkeys(data.department_ids))
        location_ids = list(dict.fromkeys(data.location_ids))
        participant_ids = list(dict.fromkeys(data.participant_user_ids))
        if self.principal.scope == "departments" and not set(department_ids).issubset(
            self.principal.departments
        ):
            raise DomainError("forbidden", "Подразделение вне области доступа", 403)
        departments = list(
            await self.session.scalars(
                select(Department).where(
                    Department.id.in_(department_ids), Department.is_active.is_(True)
                )
            )
        )
        locations = list(
            await self.session.scalars(
                select(Location).where(
                    Location.id.in_(location_ids), Location.is_active.is_(True)
                )
            )
        )
        users = list(
            await self.session.scalars(
                select(User).where(
                    User.id.in_(participant_ids), User.is_active.is_(True)
                )
            )
        )
        if len(departments) != len(department_ids) or len(users) != len(
            participant_ids
        ):
            raise DomainError(
                "invalid_reference", "Участник или область недоступны", 409
            )
        if len(locations) != len(location_ids) or any(
            location.department_id not in department_ids for location in locations
        ):
            raise DomainError(
                "invalid_location", "Место не входит в выбранную область", 409
            )
        participant_roles = set(
            await self.session.scalars(
                select(UserRole.user_id).where(
                    UserRole.user_id.in_(participant_ids),
                    UserRole.role == "inventory_auditor",
                )
            )
        )
        if participant_roles != set(participant_ids):
            raise DomainError(
                "invalid_participant_role",
                "Все участники должны иметь роль инвентаризационного аудитора",
                409,
            )
        inventory = Inventory(
            number=await self.repo.next_number(),
            title=data.title,
            basis=data.basis,
            starts_on=data.starts_on,
            ends_on=data.ends_on,
            status="draft",
            created_by=self.principal.user_id,
        )
        await self.repo.save(inventory)
        self.session.add_all(
            [
                InventoryDepartment(inventory_id=inventory.id, department_id=value)
                for value in department_ids
            ]
            + [
                InventoryLocation(inventory_id=inventory.id, location_id=value)
                for value in location_ids
            ]
            + [
                InventoryParticipant(inventory_id=inventory.id, user_id=value)
                for value in participant_ids
            ]
        )
        await self.session.flush()
        self.audit("inventories.created", inventory.id, {"number": inventory.number})
        return inventory

    async def get(self, inventory_id: UUID, *, lock: bool = False) -> Inventory:
        self.require_access()
        inventory = await self.repo.get(inventory_id, self.principal, lock=lock)
        if inventory is None:
            raise DomainError("not_found", "Инвентаризация не найдена", 404)
        return inventory

    async def view(self, inventory: Inventory) -> dict[str, object]:
        departments, locations, participants = await self.repo.relations(inventory.id)
        total, found, problems = await self.repo.progress(inventory.id)
        values = {
            column.key: getattr(inventory, column.key)
            for column in inventory.__table__.columns
        }
        values.update(
            department_ids=departments,
            location_ids=locations,
            participant_user_ids=participants,
            progress={
                "snapshot_total": total,
                "found_unique": found,
                "coverage_percent": round(100 * found / total, 2) if total else None,
                "discrepancy_objects": problems,
            },
        )
        return values

    async def offline_package(self, inventory_id: UUID) -> dict[str, object]:
        self.principal.require("inventory.observe")
        inventory = await self.get(inventory_id)
        self.expect(inventory, "open")
        if not await self.repo.is_participant(inventory.id, self.principal.user_id):
            raise DomainError("forbidden", "Вы не назначены в эту проверку", 403)
        department_ids, location_ids, _ = await self.repo.relations(inventory.id)
        location_filter = (
            Location.id.in_(location_ids)
            if location_ids
            else Location.department_id.in_(department_ids)
        )
        locations = list(
            await self.session.scalars(
                select(Location)
                .where(location_filter, Location.is_active.is_(True))
                .order_by(Location.name)
            )
        )
        return {
            "inventory": await self.view(inventory),
            "snapshot": await self.repo.snapshots(inventory.id),
            "locations": [{"id": row.id, "name": row.name} for row in locations],
            # The offline grant never outlives the maximum authenticated session.
            "offline_until": utcnow() + timedelta(hours=12),
        }

    async def open(self, inventory_id: UUID) -> Inventory:
        self.principal.require("inventory.manage")
        inventory = await self.get(inventory_id, lock=True)
        self.expect(inventory, "draft")
        departments, locations, participants = await self.repo.relations(inventory.id)
        if not participants:
            raise DomainError("participants_required", "Назначьте участников", 409)
        # All competing openings lock the same department rows in stable order.
        list(
            await self.session.scalars(
                select(Department)
                .where(Department.id.in_(departments))
                .order_by(Department.id)
                .with_for_update()
            )
        )
        if await self.repo.active_overlap(inventory.id, departments, locations):
            raise DomainError(
                "inventory_scope_conflict",
                "Область пересекается с активной проверкой",
                409,
            )
        await self.repo.create_snapshot(inventory, departments, locations)
        inventory.status = "open"
        inventory.opened_at = utcnow()
        inventory.version += 1
        self.audit("inventories.opened", inventory.id, {})
        return inventory

    async def observe(
        self, inventory_id: UUID, data: ObservationCreate
    ) -> InventoryObservation:
        self.principal.require("inventory.observe")
        inventory = await self.get(inventory_id, lock=True)
        self.expect(inventory, "open")
        if not await self.repo.is_participant(inventory.id, self.principal.user_id):
            raise DomainError("forbidden", "Вы не назначены в эту проверку", 403)
        _, locations, _ = await self.repo.relations(inventory.id)
        location = await self.session.get(Location, data.actual_location_id)
        if location is None or (locations and location.id not in locations):
            raise DomainError("invalid_location", "Место вне области проверки", 409)
        normalized = data.barcode.strip(" \t\r\n")
        request_payload = data.model_dump(mode="json") | {"barcode": normalized}
        request_hash = hashlib.sha256(
            json.dumps(request_payload, sort_keys=True).encode()
        ).hexdigest()
        previous = await self.repo.observation_by_request(inventory.id, data.request_id)
        if previous:
            if previous.request_hash != request_hash:
                raise DomainError(
                    "idempotency_conflict",
                    "request_id уже использован с другими данными",
                    409,
                )
            return previous
        if (
            len(normalized) != 14
            or not normalized.startswith("AST-")
            or not normalized[4:].isdigit()
        ):
            raise DomainError("invalid_barcode", "Некорректный формат кода", 422)
        snapshot = await self.repo.snapshot_by_barcode(inventory.id, normalized)
        asset = (
            await self.session.scalars(
                select(Asset).where(Asset.barcode == normalized).with_for_update()
            )
        ).one_or_none()
        result_kind = "found"
        if asset is None:
            result_kind = "unknown"
        elif not asset.is_active or asset.status in ("written_off", "annulled"):
            result_kind = "inactive"
        elif snapshot is None:
            result_kind = "outside_scope"
        else:
            previous_asset = await self.repo.observations_for_asset(
                inventory.id, asset.id
            )
            if previous_asset:
                result_kind = (
                    "duplicate"
                    if all(
                        row.actual_location_id == data.actual_location_id
                        for row in previous_asset
                    )
                    else "location_conflict"
                )
        observation = InventoryObservation(
            inventory_id=inventory.id,
            request_id=data.request_id,
            request_hash=request_hash,
            barcode=normalized,
            asset_id=asset.id if asset else None,
            snapshot_id=snapshot.id if snapshot else None,
            actual_location_id=data.actual_location_id,
            actual_employee_id=data.actual_employee_id,
            condition=data.condition,
            operator_id=self.principal.user_id,
            observed_at=utcnow(),
            result_kind=result_kind,
        )
        await self.repo.save(observation)
        self.audit("inventory.observed", observation.id, {"result": result_kind})
        return observation

    @staticmethod
    def photo_required(observation: InventoryObservation) -> bool:
        return observation.condition == "damaged" or observation.result_kind in {
            "unknown",
            "outside_scope",
            "inactive",
            "location_conflict",
        }

    async def observation_with_access(
        self, observation_id: UUID
    ) -> tuple[InventoryObservation, Inventory]:
        observation = await self.repo.observation(observation_id)
        if observation is None:
            raise DomainError("not_found", "Наблюдение не найдено", 404)
        inventory = await self.get(observation.inventory_id)
        return observation, inventory

    def normalize_photo(self, content: bytes, declared_mime: str) -> tuple[bytes, str]:
        if len(content) > self.photo_max_bytes:
            raise DomainError(
                "photo_too_large", "Размер фотографии превышает 2 МБ", 422
            )
        try:
            with Image.open(BytesIO(content)) as source:
                source.verify()
            with Image.open(BytesIO(content)) as source:
                actual_format = source.format
                if actual_format not in {"JPEG", "WEBP"}:
                    raise DomainError(
                        "invalid_photo_format", "Разрешены только JPEG и WebP", 422
                    )
                actual_mime = "image/jpeg" if actual_format == "JPEG" else "image/webp"
                if declared_mime != actual_mime:
                    raise DomainError(
                        "invalid_photo_mime", "MIME-тип не соответствует файлу", 422
                    )
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                output = BytesIO()
                if actual_mime == "image/jpeg":
                    image.save(output, format="JPEG", quality=85, optimize=True)
                else:
                    image.save(output, format="WEBP", quality=82, method=4)
        except (UnidentifiedImageError, OSError, ValueError) as error:
            raise DomainError(
                "invalid_photo", "Файл не является допустимой фотографией", 422
            ) from error
        normalized = output.getvalue()
        if len(normalized) > self.photo_max_bytes:
            raise DomainError(
                "photo_too_large", "Размер фотографии превышает 2 МБ", 422
            )
        return normalized, actual_mime

    async def add_photo(
        self,
        observation_id: UUID,
        client_id: UUID,
        content: bytes,
        declared_mime: str,
    ) -> InventoryObservationPhoto:
        self.principal.require("inventory.observe")
        observation, inventory = await self.observation_with_access(observation_id)
        self.expect(inventory, "open")
        if not await self.repo.is_participant(inventory.id, self.principal.user_id):
            raise DomainError("forbidden", "Вы не назначены в эту проверку", 403)
        normalized, mime_type = self.normalize_photo(content, declared_mime)
        checksum = hashlib.sha256(normalized).hexdigest()
        existing = await self.repo.photo_by_client_id(client_id)
        if existing:
            if existing.observation_id != observation.id or existing.sha256 != checksum:
                raise DomainError(
                    "idempotency_conflict",
                    "UUID фотографии уже использован с другими данными",
                    409,
                )
            return existing
        if len(await self.repo.photos(observation.id)) >= 3:
            raise DomainError(
                "photo_limit", "Для наблюдения разрешено не более трёх фото", 422
            )
        suffix = ".jpg" if mime_type == "image/jpeg" else ".webp"
        storage_name = f"{uuid4().hex}{suffix}"
        self.photo_storage.mkdir(parents=True, exist_ok=True)
        destination = self.photo_storage / storage_name
        temporary = self.photo_storage / f".{storage_name}.tmp"
        try:
            temporary.write_bytes(normalized)
            os.replace(temporary, destination)
            photo = InventoryObservationPhoto(
                client_id=client_id,
                observation_id=observation.id,
                mime_type=mime_type,
                size_bytes=len(normalized),
                sha256=checksum,
                storage_name=storage_name,
                created_by=self.principal.user_id,
            )
            await self.repo.save(photo)
        except Exception:
            temporary.unlink(missing_ok=True)
            destination.unlink(missing_ok=True)
            raise
        self.audit(
            "inventory.photo_added", photo.id, {"observation_id": str(observation.id)}
        )
        return photo

    async def list_photos(
        self, observation_id: UUID
    ) -> list[InventoryObservationPhoto]:
        await self.observation_with_access(observation_id)
        return await self.repo.photos(observation_id)

    async def get_photo(
        self, photo_id: UUID
    ) -> tuple[InventoryObservationPhoto, bytes]:
        photo = await self.repo.photo(photo_id)
        if photo is None:
            raise DomainError("not_found", "Фотография не найдена", 404)
        await self.observation_with_access(photo.observation_id)
        path = self.photo_storage / photo.storage_name
        if not path.is_file():
            raise DomainError("photo_unavailable", "Файл фотографии недоступен", 404)
        return photo, path.read_bytes()

    async def delete_photo(self, photo_id: UUID) -> None:
        self.principal.require("inventory.observe")
        photo = await self.repo.photo(photo_id)
        if photo is None:
            raise DomainError("not_found", "Фотография не найдена", 404)
        observation, inventory = await self.observation_with_access(
            photo.observation_id
        )
        self.expect(inventory, "open")
        if (
            observation.operator_id != self.principal.user_id
            or not await self.repo.is_participant(inventory.id, self.principal.user_id)
        ):
            raise DomainError("forbidden", "Удаление фотографии недоступно", 403)
        await self.session.delete(photo)
        await self.session.flush()
        (self.photo_storage / photo.storage_name).unlink(missing_ok=True)
        self.audit("inventory.photo_deleted", photo.id, {})

    async def review(self, inventory_id: UUID) -> Inventory:
        self.principal.require("inventory.manage")
        inventory = await self.get(inventory_id, lock=True)
        self.expect(inventory, "open")
        observations = await self.repo.observations(inventory.id)
        photo_counts = await self.repo.photo_counts(inventory.id)
        if any(
            self.photo_required(item) and not photo_counts.get(item.id, 0)
            for item in observations
            if not item.excluded
        ):
            raise DomainError(
                "required_photo_missing",
                "Для проблемных наблюдений требуется фотоподтверждение",
                409,
            )
        await self.calculate_discrepancies(inventory)
        inventory.status = "review"
        inventory.collection_finished_at = utcnow()
        inventory.version += 1
        self.audit("inventories.reviewed", inventory.id, {})
        return inventory

    async def reopen(self, inventory_id: UUID) -> Inventory:
        self.principal.require("inventory.manage")
        inventory = await self.get(inventory_id, lock=True)
        self.expect(inventory, "review")
        inventory.status = "open"
        inventory.version += 1
        self.audit("inventories.reopened", inventory.id, {})
        return inventory

    async def submit(self, inventory_id: UUID) -> Inventory:
        self.principal.require("inventory.manage")
        inventory = await self.get(inventory_id, lock=True)
        self.expect(inventory, "review")
        discrepancies = await self.repo.discrepancies(inventory.id)
        if any(not item.decision for item in discrepancies):
            raise DomainError(
                "unresolved_discrepancies",
                "Для всех расхождений требуется решение",
                409,
            )
        inventory.status = "approval"
        inventory.submitted_at = utcnow()
        inventory.rejection_reason = None
        inventory.version += 1
        self.audit("inventories.submitted", inventory.id, {})
        return inventory

    async def approve(self, inventory_id: UUID) -> Inventory:
        self.principal.require("inventory.approve")
        inventory = await self.get(inventory_id, lock=True)
        self.expect(inventory, "approval")
        if (
            inventory.created_by == self.principal.user_id
            or await self.repo.is_participant(inventory.id, self.principal.user_id)
        ):
            raise DomainError(
                "self_approval_forbidden",
                "Участник проверки не может утвердить итог",
                409,
            )
        inventory.status = "closed"
        inventory.approved_by = self.principal.user_id
        inventory.approved_at = utcnow()
        inventory.closed_at = inventory.approved_at
        inventory.version += 1
        self.audit("inventories.approved", inventory.id, {})
        return inventory

    async def reject(self, inventory_id: UUID, reason: str) -> Inventory:
        self.principal.require("inventory.approve")
        inventory = await self.get(inventory_id, lock=True)
        self.expect(inventory, "approval")
        inventory.status = "review"
        inventory.rejection_reason = reason
        inventory.version += 1
        self.audit("inventories.rejected", inventory.id, {"reason": reason})
        return inventory

    async def cancel(self, inventory_id: UUID, reason: str) -> Inventory:
        self.principal.require("inventory.manage")
        inventory = await self.get(inventory_id, lock=True)
        if inventory.status not in ("draft", "open", "review"):
            raise DomainError("invalid_state", "Инвентаризацию нельзя отменить", 409)
        inventory.status = "cancelled"
        inventory.cancellation_reason = reason
        inventory.version += 1
        self.audit("inventories.cancelled", inventory.id, {"reason": reason})
        return inventory

    async def decide(
        self, discrepancy_id: UUID, decision: str, comment: str
    ) -> InventoryDiscrepancy:
        self.principal.require("inventory.manage")
        discrepancy = await self.session.get(InventoryDiscrepancy, discrepancy_id)
        if discrepancy is None:
            raise DomainError("not_found", "Расхождение не найдено", 404)
        inventory = await self.get(discrepancy.inventory_id, lock=True)
        self.expect(inventory, "review")
        discrepancy.decision = decision
        discrepancy.comment = comment
        discrepancy.reviewed_by = self.principal.user_id
        discrepancy.resolved_at = utcnow()
        discrepancy.version += 1
        self.audit("inventory_discrepancy.decided", discrepancy.id, {})
        return discrepancy

    async def calculate_discrepancies(self, inventory: Inventory) -> None:
        await self.repo.clear_discrepancies(inventory.id)
        snapshots = await self.repo.snapshots(inventory.id)
        observations = await self.repo.observations(inventory.id)
        by_snapshot: dict[UUID, list[InventoryObservation]] = {}
        for observation in observations:
            if observation.excluded or observation.snapshot_id is None:
                continue
            by_snapshot.setdefault(observation.snapshot_id, []).append(observation)
        discrepancies: list[InventoryDiscrepancy] = []
        for snapshot in snapshots:
            rows = by_snapshot.get(snapshot.id, [])
            expected: dict[str, object] = {
                "location_id": str(snapshot.location_id),
                "employee_id": str(snapshot.responsible_employee_id)
                if snapshot.responsible_employee_id
                else None,
                "status": snapshot.asset_status,
            }
            if not rows:
                discrepancies.append(
                    self.discrepancy(
                        inventory.id,
                        "D01",
                        snapshot.barcode,
                        expected,
                        {},
                        snapshot.id,
                        None,
                        snapshot.asset_id,
                    )
                )
                continue
            distinct_locations = {row.actual_location_id for row in rows}
            latest = rows[0]
            actual: dict[str, object] = {
                "location_id": str(latest.actual_location_id),
                "employee_id": str(latest.actual_employee_id)
                if latest.actual_employee_id
                else None,
                "condition": latest.condition,
            }
            if len(distinct_locations) > 1:
                discrepancies.append(
                    self.discrepancy(
                        inventory.id,
                        "D08",
                        snapshot.barcode,
                        expected,
                        actual,
                        snapshot.id,
                        latest.id,
                        snapshot.asset_id,
                    )
                )
            if latest.actual_location_id != snapshot.location_id:
                discrepancies.append(
                    self.discrepancy(
                        inventory.id,
                        "D04",
                        snapshot.barcode,
                        expected,
                        actual,
                        snapshot.id,
                        latest.id,
                        snapshot.asset_id,
                    )
                )
            if latest.actual_employee_id is None or latest.condition is None:
                discrepancies.append(
                    self.discrepancy(
                        inventory.id,
                        "D09",
                        snapshot.barcode,
                        expected,
                        actual,
                        snapshot.id,
                        latest.id,
                        snapshot.asset_id,
                    )
                )
            elif latest.actual_employee_id != snapshot.responsible_employee_id:
                discrepancies.append(
                    self.discrepancy(
                        inventory.id,
                        "D05",
                        snapshot.barcode,
                        expected,
                        actual,
                        snapshot.id,
                        latest.id,
                        snapshot.asset_id,
                    )
                )
            if latest.condition in ("damaged", "other"):
                discrepancies.append(
                    self.discrepancy(
                        inventory.id,
                        "D06",
                        snapshot.barcode,
                        expected,
                        actual,
                        snapshot.id,
                        latest.id,
                        snapshot.asset_id,
                    )
                )
        for observation in observations:
            if observation.excluded:
                continue
            code = {"unknown": "D03", "outside_scope": "D02", "inactive": "D07"}.get(
                observation.result_kind
            )
            if code:
                discrepancies.append(
                    self.discrepancy(
                        inventory.id,
                        code,
                        observation.barcode,
                        {},
                        {"location_id": str(observation.actual_location_id)},
                        None,
                        observation.id,
                        observation.asset_id,
                    )
                )
        self.session.add_all(discrepancies)
        await self.session.flush()

    def discrepancy(
        self,
        inventory_id: UUID,
        code: str,
        barcode: str,
        expected: dict[str, object],
        actual: dict[str, object],
        snapshot_id: UUID | None,
        observation_id: UUID | None,
        asset_id: UUID | None,
    ) -> InventoryDiscrepancy:
        return InventoryDiscrepancy(
            inventory_id=inventory_id,
            code=code,
            snapshot_id=snapshot_id,
            observation_id=observation_id,
            asset_id=asset_id,
            barcode=barcode,
            expected=expected,
            actual=actual,
        )

    async def report(self, inventory_id: UUID, format_name: str) -> bytes:
        if not permissions(self.principal.roles).intersection(
            {
                "inventory.manage",
                "inventory.observe",
                "inventory.approve",
                "analytics.read",
            }
        ):
            raise DomainError("forbidden", "Недостаточно полномочий", 403)
        inventory = await self.get(inventory_id)
        if inventory.status != "closed":
            raise DomainError(
                "report_not_ready", "Отчёт доступен после утверждения", 409
            )
        previous = await self.repo.report(inventory.id, format_name, inventory.version)
        template_version = "inventory-neutral-v3"
        if previous and previous.template_version == template_version:
            return previous.content
        snapshots, discrepancies = await self.repo.report_rows(inventory.id)
        values = await self.report_values(inventory, snapshots, discrepancies)
        content = (
            self.build_docx(values) if format_name == "docx" else self.build_pdf(values)
        )
        report = previous or InventoryReport(
            inventory_id=inventory.id,
            format=format_name,
            result_version=inventory.version,
        )
        report.template_version = template_version
        report.values = values
        report.checksum = hashlib.sha256(content).hexdigest()
        report.content = content
        report.generated_at = utcnow()
        await self.repo.save(report)
        self.audit("inventory_report.generated", report.id, {"format": format_name})
        return content

    async def report_values(
        self,
        inventory: Inventory,
        snapshots: list[InventorySnapshot],
        discrepancies: list[InventoryDiscrepancy],
    ) -> dict[str, object]:
        _, _, participant_ids = await self.repo.relations(inventory.id)
        participant_employees = list(
            await self.session.scalars(
                select(Employee).where(Employee.user_id.in_(participant_ids))
            )
        )
        approver_employee = (
            await self.session.scalar(
                select(Employee).where(Employee.user_id == inventory.approved_by)
            )
            if inventory.approved_by
            else None
        )
        referenced_ids: set[UUID] = set()
        for item in discrepancies:
            for values in (item.expected, item.actual):
                for key in ("location_id", "employee_id"):
                    raw = values.get(key)
                    if isinstance(raw, str):
                        try:
                            referenced_ids.add(UUID(raw))
                        except ValueError:
                            pass
        locations = {
            item.id: item.name
            for item in await self.session.scalars(
                select(Location).where(Location.id.in_(referenced_ids))
            )
        }
        employees = {
            item.id: item.full_name
            for item in await self.session.scalars(
                select(Employee).where(Employee.id.in_(referenced_ids))
            )
        }
        rows = []
        photo_entities = list(
            await self.session.scalars(
                select(InventoryObservationPhoto)
                .join(
                    InventoryObservation,
                    InventoryObservation.id == InventoryObservationPhoto.observation_id,
                )
                .where(InventoryObservation.inventory_id == inventory.id)
                .order_by(InventoryObservationPhoto.created_at)
            )
        )
        observations = {
            row.id: row for row in await self.repo.observations(inventory.id)
        }
        photo_counts: dict[UUID, int] = {}
        for photo in photo_entities:
            photo_counts[photo.observation_id] = (
                photo_counts.get(photo.observation_id, 0) + 1
            )
        for item in discrepancies:
            rows.append(
                {
                    "code": item.code,
                    "description": DISCREPANCY_LABELS.get(item.code, "Расхождение"),
                    "barcode": item.barcode,
                    "expected": self.describe_facts(
                        item.expected, locations, employees
                    ),
                    "actual": self.describe_facts(item.actual, locations, employees),
                    "decision": item.decision or "Решение не указано",
                    "comment": item.comment or "",
                    "photo_count": photo_counts.get(item.observation_id, 0)
                    if item.observation_id
                    else 0,
                }
            )
        approved_at = ""
        if inventory.approved_at:
            approved_at = inventory.approved_at.astimezone(
                ZoneInfo(self.timezone)
            ).strftime("%d.%m.%Y %H:%M")
        return {
            "number": inventory.number,
            "title": inventory.title,
            "basis": inventory.basis,
            "period": f"{inventory.starts_on:%d.%m.%Y} - {inventory.ends_on:%d.%m.%Y}",
            "approved_at": approved_at,
            "timezone": self.timezone,
            "approver": approver_employee.full_name
            if approver_employee
            else "ФИО согласующего не указано",
            "approver_position": approver_employee.position
            if approver_employee
            else "Руководитель организации",
            "participants": [item.full_name for item in participant_employees],
            "snapshot_total": len(snapshots),
            "discrepancy_total": len(discrepancies),
            "rows": rows,
            "photos": [
                {
                    "storage_name": photo.storage_name,
                    "barcode": observations[photo.observation_id].barcode,
                    "created_at": photo.created_at.astimezone(
                        ZoneInfo(self.timezone)
                    ).strftime("%d.%m.%Y %H:%M"),
                }
                for photo in photo_entities
                if photo.observation_id in observations
            ],
        }

    def describe_facts(
        self,
        values: dict[str, object],
        locations: dict[UUID, str],
        employees: dict[UUID, str],
    ) -> str:
        if not values:
            return "Сведения отсутствуют"
        result: list[str] = []
        location_id = values.get("location_id")
        if isinstance(location_id, str):
            try:
                result.append(
                    f"Место: {locations.get(UUID(location_id), 'Не указано')}"
                )
            except ValueError:
                result.append("Место: не указано")
        employee_id = values.get("employee_id")
        if isinstance(employee_id, str):
            try:
                result.append(
                    f"Ответственный: {employees.get(UUID(employee_id), 'Не указан')}"
                )
            except ValueError:
                result.append("Ответственный: не указан")
        elif "employee_id" in values:
            result.append("Ответственный: не указан")
        status = values.get("status")
        if isinstance(status, str):
            result.append(f"Учётный статус: {ASSET_STATUS_LABELS.get(status, status)}")
        condition = values.get("condition")
        if isinstance(condition, str):
            result.append(f"Состояние: {CONDITION_LABELS.get(condition, condition)}")
        elif "condition" in values:
            result.append("Состояние: не указано")
        return "; ".join(result) or "Сведения отсутствуют"

    def build_docx(self, values: dict[str, object]) -> bytes:
        document = Document()
        section = document.sections[0]
        section.orientation = WD_ORIENT.LANDSCAPE
        section.page_width = Cm(29.7)
        section.page_height = Cm(21)
        section.top_margin = Cm(1.7)
        section.bottom_margin = Cm(1.7)
        section.left_margin = Cm(1.8)
        section.right_margin = Cm(1.8)
        styles = document.styles
        styles["Normal"].font.name = "Arial"
        styles["Normal"].font.size = Pt(10)
        title_properties = styles["Title"].element.get_or_add_pPr()
        title_border = title_properties.find(qn("w:pBdr"))
        if title_border is not None:
            title_properties.remove(title_border)
        approval = document.add_paragraph()
        approval.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        approval.add_run(
            "Демонстрационный отчёт — не утверждён комиссией\n"
            if values.get("demo_unapproved")
            else "УТВЕРЖДАЮ\n"
        ).bold = True
        approval.add_run(
            f"{values['approver_position']}\n{values['approver']}\n"
            f"{values['approved_at']} ({values['timezone']})"
        )
        title = document.add_paragraph(style="Title")
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        title_run = title.add_run("Итоговая ведомость инвентаризации")
        title_run.font.size = Pt(24)
        title_run.font.color.rgb = RGBColor(0, 0, 0)
        document.add_paragraph(f"Номер: {values['number']}")
        document.add_paragraph(f"Наименование: {values['title']}")
        document.add_paragraph(f"Основание: {values['basis']}")
        document.add_paragraph(f"Период: {values['period']}")
        document.add_paragraph(
            "Состав комиссии: " + ", ".join(cast(list[str], values["participants"]))
        )
        summary = (
            f"Проверено объектов: {values['snapshot_total']}. "
            f"Расхождений: {values['discrepancy_total']}."
        )
        document.add_paragraph(summary)
        table = document.add_table(rows=1, cols=5)
        table.style = "Table Grid"
        table.autofit = False
        headers = ("Расхождение", "Метка", "Ожидалось", "Фактически", "Решение")
        widths = (Cm(4.6), Cm(3.4), Cm(5.7), Cm(5.7), Cm(6.5))
        for cell, text_value, width in zip(
            table.rows[0].cells, headers, widths, strict=True
        ):
            cell.text = text_value
            cell.width = width
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            shading = OxmlElement("w:shd")
            shading.set(qn("w:fill"), "173F36")
            cell._tc.get_or_add_tcPr().append(shading)
            for run in cell.paragraphs[0].runs:
                run.font.bold = True
                run.font.color.rgb = RGBColor(255, 255, 255)
        rows = cast(list[dict[str, str | int]], values["rows"])
        if not rows:
            row = table.add_row().cells
            row[0].text = "-"
            row[1].merge(row[4]).text = "Расхождений не выявлено"
        for item in rows:
            cells = table.add_row().cells
            values_by_column = (
                f"{item['code']} - {item['description']}",
                str(item["barcode"]),
                str(item["expected"]),
                str(item["actual"]),
                str(item["decision"])
                + (f". {item['comment']}" if item["comment"] else "")
                + f". Фото: {item['photo_count']}",
            )
            for index, (text_value, width) in enumerate(
                zip(values_by_column, widths, strict=True)
            ):
                cells[index].text = text_value
                cells[index].width = width
                cells[index].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        document.add_paragraph(
            "Председатель комиссии __________________ / __________________"
        )
        document.add_paragraph(
            "Согласующий ____________________________ / __________________"
        )
        photos = cast(list[dict[str, str]], values["photos"])
        if photos:
            document.add_page_break()  # type: ignore[no-untyped-call]
            document.add_heading("Приложение: фотоподтверждения", level=1)
            for index, photo in enumerate(photos, start=1):
                path = self.photo_storage / photo["storage_name"]
                if not path.is_file():
                    continue
                document.add_paragraph(
                    f"Фото {index}. Метка {photo['barcode']}, "
                    f"{photo['created_at']} ({values['timezone']})"
                )
                document.add_picture(str(path), width=Cm(13))
        stream = BytesIO()
        document.save(stream)
        return stream.getvalue()

    def build_pdf(self, values: dict[str, object]) -> bytes:
        stream = BytesIO()
        font_path = _font_path()
        font_name = "Helvetica"
        if font_path:
            font_name = "InventoryReportFont"
            if font_name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(font_name, str(font_path)))
        styles = getSampleStyleSheet()
        for style in styles.byName.values():
            style.fontName = font_name
        document = SimpleDocTemplate(
            stream,
            pagesize=landscape(A4),
            leftMargin=14 * mm,
            rightMargin=14 * mm,
            topMargin=12 * mm,
            bottomMargin=12 * mm,
        )
        approval_text = (
            f"<b>УТВЕРЖДАЮ</b><br/>{escape(str(values['approver_position']))}<br/>"
            f"{escape(str(values['approver']))}<br/>{values['approved_at']} "
            f"({escape(str(values['timezone']))})"
        )
        summary = (
            f"Проверено объектов: {values['snapshot_total']}. "
            f"Расхождений: {values['discrepancy_total']}."
        )
        if values.get("demo_unapproved"):
            approval_text = "<b>Демонстрационный отчёт — не утверждён комиссией</b>"
        story: list[object] = [
            Paragraph(
                approval_text,
                styles["Normal"],
            ),
            Spacer(1, 8 * mm),
            Paragraph("Итоговая ведомость инвентаризации", styles["Title"]),
            Paragraph(
                f"Номер: {values['number']} &nbsp;&nbsp; Период: {values['period']}",
                styles["Normal"],
            ),
            Paragraph(f"Основание: {values['basis']}", styles["Normal"]),
            Paragraph(
                "Состав комиссии: "
                + ", ".join(cast(list[str], values["participants"])),
                styles["Normal"],
            ),
            Paragraph(summary, styles["Normal"]),
            Spacer(1, 4 * mm),
        ]
        table_style = styles["BodyText"]
        table_style.fontSize = 7
        table_style.leading = 9
        data = [["Расхождение", "Метка", "Ожидалось", "Фактически", "Решение"]]
        rows = cast(list[dict[str, str | int]], values["rows"])
        if rows:
            for item in rows:
                values_by_column = (
                    f"{item['code']} - {item['description']}",
                    str(item["barcode"]),
                    str(item["expected"]),
                    str(item["actual"]),
                    str(item["decision"])
                    + (f". {item['comment']}" if item["comment"] else "")
                    + f". Фото: {item['photo_count']}",
                )
                data.append(
                    [
                        Paragraph(escape(str(value)), table_style)
                        for value in values_by_column
                    ]
                )
        else:
            data.append(["-", "-", "Расхождений не выявлено", "-", "-"])
        table = Table(
            data,
            colWidths=[42 * mm, 32 * mm, 56 * mm, 56 * mm, 68 * mm],
            repeatRows=1,
        )
        table.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, -1), font_name),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#173F36")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D9D9D9")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.extend(
            [
                table,
                Spacer(1, 8 * mm),
                Paragraph(
                    "Председатель комиссии __________________ / __________________",
                    styles["Normal"],
                ),
                Paragraph(
                    "Согласующий ____________________________ / __________________",
                    styles["Normal"],
                ),
            ]
        )
        photos = cast(list[dict[str, str]], values["photos"])
        if photos:
            story.extend(
                [
                    PageBreak(),
                    Paragraph("Приложение: фотоподтверждения", styles["Title"]),
                ]
            )
            for index, photo in enumerate(photos, start=1):
                path = self.photo_storage / photo["storage_name"]
                if not path.is_file():
                    continue
                story.append(
                    Paragraph(
                        f"Фото {index}. Метка {escape(photo['barcode'])}, "
                        f"{photo['created_at']} ({escape(str(values['timezone']))})",
                        styles["Normal"],
                    )
                )
                story.append(ReportImage(str(path), width=120 * mm, height=75 * mm))
                story.append(Spacer(1, 5 * mm))
        document.build(story)
        return stream.getvalue()

    def expect(self, inventory: Inventory, *statuses: str) -> None:
        if inventory.status not in statuses:
            raise DomainError(
                "invalid_state", "Команда недоступна в текущем состоянии", 409
            )

    def audit(self, action: str, object_id: UUID, after: dict[str, object]) -> None:
        record(
            self.session,
            actor=self.principal.user_id,
            action=action,
            trace_id=self.trace_id,
            object_type="inventories",
            object_id=object_id,
            after=after,
        )


def observation_view(observation: InventoryObservation) -> dict[str, object]:
    values = {
        column.key: getattr(observation, column.key)
        for column in observation.__table__.columns
    }
    values["message"] = RESULT_MESSAGES[observation.result_kind]
    return values
