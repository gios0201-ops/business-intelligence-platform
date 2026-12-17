"""Помощники тестов Admin workflow загрузок (этап 11).

Книги генерируются программно из справочников тестовой БД, значения синтетические, год —
2027 (в календаре seed, без исторических данных). Пользователи — в домене `example.test`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, text

from app.services.auth.service import AuthPrincipal
from app.services.imports.admin.service import AdminImportService, ImportDetails
from app.services.imports.application.import_service import ImportService, PlanVersionRequest
from app.services.imports.application.safety import SafetyLimits
from app.services.imports.application.storage import LocalFileStorage
from app.services.imports.references import ReferenceData
from tests.integration.auth_helpers import START, email
from tests.integration.imports_helpers import build_workbook, fact_row

YEAR = 2027
ADMIN_EMAIL = email("imports-admin")


def principal(user_id: int, address: str = ADMIN_EMAIL) -> AuthPrincipal:
    return AuthPrincipal(
        user_id=user_id,
        email=address,
        full_name=None,
        roles=frozenset({"ADMIN"}),
        session_expires_at=START,
    )


def fact_rows(*months: int, amount: float = 1.25) -> list[dict[str, Any]]:
    return [fact_row(date(YEAR, month, 10), amount=amount) for month in months]


def stored_files(storage_dir: Path) -> list[Path]:
    if not storage_dir.exists():
        return []
    return sorted(path for path in storage_dir.rglob("*") if path.is_file())


def audit_actions(engine: Engine) -> list[tuple[str, str, int | None]]:
    with engine.connect() as connection:
        return [
            (row.action, row.entity_id, row.user_id)
            for row in connection.execute(
                text(
                    "SELECT action, entity_id, user_id FROM audit_log "
                    "WHERE entity = 'import_batch' ORDER BY id"
                )
            )
        ]


@dataclass
class Workflow:
    engine: Engine
    service: AdminImportService
    imports: ImportService
    storage_dir: Path
    admin_id: int
    references: ReferenceData
    limits: SafetyLimits

    @property
    def actor(self) -> AuthPrincipal:
        return principal(self.admin_id)

    def workbook(
        self, dataset_type: str, rows: Sequence[Mapping[str, Any]], **kwargs: Any
    ) -> bytes:
        return build_workbook(dataset_type, self.references, rows, **kwargs)

    def upload(
        self,
        dataset_type: str,
        rows: Sequence[Mapping[str, Any]] = (),
        *,
        payload: bytes | None = None,
        file_name: str = "upload.xlsx",
        plan_version: PlanVersionRequest | None = None,
        limits_year: int | None = None,
        version: int | None = None,
    ) -> ImportDetails:
        """`limits_year` — год загрузки лимитов, `version` — версия шаблона файла (D145)."""
        if payload is None:
            payload = self.workbook(dataset_type, rows, version=version)
        return self.service.upload(
            self.actor,
            payload=payload,
            file_name=file_name,
            dataset_type=dataset_type,
            plan_version=plan_version,
            limits_year=limits_year,
        )

    def applied(
        self,
        dataset_type: str,
        rows: Sequence[Mapping[str, Any]],
        *,
        limits_year: int | None = None,
    ) -> int:
        details = self.upload(dataset_type, rows, limits_year=limits_year)
        return self.apply(details.item.batch_id).item.batch_id

    def applied_without_date(
        self,
        dataset_type: str,
        rows: Sequence[Mapping[str, Any]],
    ) -> int:
        """Применение, не датирующее свои месяцы: так выглядят данные, загруженные до D156.

        Дату ставит само применение, поэтому «месяц без даты» воспроизводится снятием
        отметки именно с месяцев этой загрузки — как у данных прежних версий приложения.
        """
        batch_id = self.applied(dataset_type, rows)
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "DELETE FROM period_actualization WHERE period_id IN ("
                    "  SELECT period_id FROM dataset_version_active WHERE batch_id = :batch_id)"
                ),
                {"batch_id": batch_id},
            )
        return batch_id

    def apply(
        self,
        batch_id: int,
        *,
        selected_periods: Sequence[int] | None = None,
    ) -> ImportDetails:
        return self.service.apply(self.actor, batch_id, selected_periods=selected_periods)

    def imports_at(self, moment: datetime) -> ImportService:
        """Прикладной сервис с заданным временем: дата актуализации берётся из него (D156)."""
        return ImportService(
            self.engine,
            LocalFileStorage(self.storage_dir),
            self.limits,
            clock=lambda: moment,
        )
