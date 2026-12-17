"""Admin workflow загрузок поверх существующего сервиса импорта (этап 11, D78–D83).

Второго механизма загрузки, версий и отката здесь нет. Модуль:

* вызывает `ImportService.import_payload` без применения (`apply=False`) и с запретом
  дубликатов, `apply_validated_batch` и `rollback_import` — с реальным исполнителем;
* переводит отказы разбора в ошибки приёма файла (размер, формат, «не шаблон»);
* читает историю и детали загрузки для интерфейса: счётчики, замечания, сводку, активные и
  заменяемые периоды, закрытые периоды, возможность применения и отката с причиной.

Пути хранилища, SHA256 и содержимое файла наружу не отдаются.
"""

import hashlib
import logging
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Final, Literal

from sqlalchemy import Connection, Engine, text

from app.core import metrics
from app.core.config import Settings
from app.models.imports import DATASET_TYPES
from app.services.auth.service import AuthPrincipal, utc_now
from app.services.calculations.context import snapshot_connection
from app.services.imports import errors
from app.services.imports.admin.errors import (
    ImportFileRejectedError,
    ImportFileTooLargeError,
    ImportFileTypeUnsupportedError,
    ImportFileUnavailableError,
    ImportRollbackNotAllowedError,
)
from app.services.imports.application import (
    activation,
    cancellation,
    lifecycle,
    periods,
    storage,
    versioning,
)
from app.services.imports.application.import_service import (
    APPLY_PENDING_CONFIRMATION,
    SOURCE_SYSTEM_EXCEL,
    ApplyNotAllowedError,
    BatchHasErrorsError,
    BatchNotApplicableError,
    BatchNotFoundError,
    DuplicateImportError,
    ImportRejected,
    ImportService,
    PlanVersionRequest,
    build_limits,
)
from app.services.imports.application.rollback import RollbackError
from app.services.imports.application.summary import (
    SUMMARY_FILE_NAME,
    ImportSummary,
    SummaryFormatError,
    from_json,
)
from app.services.imports.references import load_reference_data
from app.services.imports.templates import generator, spec
from app.services.imports.validation import SEVERITY_ERROR, SEVERITY_WARNING

logger = logging.getLogger(__name__)

MAX_PAGE_SIZE: Final = 100
PLAN_VERSION_DATASETS: Final = frozenset({"FIN_PLAN"})
#: Наборы, у которых год загрузки задаёт пользователь, а не файл (D145).
EXPLICIT_YEAR_DATASETS: Final = frozenset({"LIMITS_INPUT"})

# Коды отказа разбора, которые означают «это не файл .xlsx» или «файл слишком большой».
_TOO_LARGE_CODES: Final = frozenset({errors.FILE_TOO_LARGE, errors.XLSX_TOO_LARGE_UNCOMPRESSED})
_UNSUPPORTED_CODES: Final = frozenset(
    {
        errors.FILE_NOT_XLSX,
        errors.FILE_UNREADABLE,
        errors.ENCRYPTED_XLSX,
        errors.MACRO_NOT_ALLOWED,
        errors.UNSAFE_ARCHIVE_ENTRY,
    }
)

ApplyBlockReason = Literal[
    "STATUS",
    "HAS_ERRORS",
    "PENDING_BUSINESS_CONFIRMATION",
    "UNSUPPORTED_SOURCE",
    "PERIOD_CLOSED",
    "FILE_DELETED",
]
#: Почему оригинал файла нельзя удалить: удалять нечего (D149).
FileDeleteBlockReason = Literal["NO_FILE", "UNSUPPORTED_SOURCE"]
RollbackBlockReason = Literal["STATUS", "UNSUPPORTED_SOURCE", "NOT_LATEST_VERSION", "PERIOD_CLOSED"]
# Активация сохранённой версии (D138) и отмена непринятой загрузки (D139).
ActivationBlockReason = Literal[
    "STATUS",
    "NEVER_APPLIED",
    "UNSUPPORTED_SOURCE",
    "PERIOD_CLOSED",
    "OUT_OF_SCOPE",
    "PARTIAL_NOT_SUPPORTED",
]
CancelBlockReason = Literal["ALREADY_CANCELLED", "IN_PROGRESS", "APPLIED", "UNSUPPORTED_SOURCE"]

# Ожидаемые отказы операций — API отвечает на них 4xx. В метриках это `rejected`; остальные
# исключения (включая расхождение файла и БД) — `failure`.
OPERATION_REJECTIONS: Final = (
    ImportFileTooLargeError,
    ImportFileTypeUnsupportedError,
    ImportFileRejectedError,
    DuplicateImportError,
    BatchNotFoundError,
    BatchNotApplicableError,
    BatchHasErrorsError,
    ApplyNotAllowedError,
    periods.ClosedPeriodError,
    RollbackError,
    ImportRollbackNotAllowedError,
    activation.ActivationError,
    cancellation.CancellationError,
)


@dataclass(frozen=True, slots=True)
class DatasetInfo:
    dataset_type: str
    title: str
    requires_plan_version: bool
    #: Год загрузки выбирает пользователь: из файла он не выводится (D145).
    requires_year: bool
    #: Данные можно актуализировать за выбранные месяцы; годовые наборы — целиком (D150).
    supports_partial_periods: bool
    can_apply: bool


@dataclass(frozen=True, slots=True)
class PlanVersionInfo:
    code: str
    name: str
    year: int
    status: str


@dataclass(frozen=True, slots=True)
class DatasetCatalog:
    datasets: tuple[DatasetInfo, ...]
    plan_versions: tuple[PlanVersionInfo, ...]
    max_file_size_bytes: int
    #: Годы календаря: из них выбирается год загрузки там, где его задаёт пользователь (D145).
    years: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class ImportItem:
    batch_id: int
    dataset_type: str
    status: str
    source_system: str
    year: int
    version_no: int
    period_from: int
    period_to: int
    original_filename: str | None
    created_at: datetime
    created_by: str | None
    applied_at: datetime | None
    rows_total: int
    rows_valid: int
    rows_rejected: int
    rows_ignored_empty: int
    errors: int
    warnings: int
    #: Оригинал файла удалён из хранилища (D149); сама загрузка и её история остаются.
    file_deleted: bool = False


@dataclass(frozen=True, slots=True)
class ImportPage:
    items: tuple[ImportItem, ...]
    total: int
    # Причина запрета отката по `batch_id` (None — откат разрешён): те же правила, что в деталях.
    rollback_block_reasons: dict[int, RollbackBlockReason | None] = field(default_factory=dict)
    # То же для активации сохранённой версии (D138) и отмены непринятой загрузки (D139).
    activation_block_reasons: dict[int, ActivationBlockReason | None] = field(default_factory=dict)
    cancel_block_reasons: dict[int, CancelBlockReason | None] = field(default_factory=dict)
    active_periods: dict[int, tuple[int, ...]] = field(default_factory=dict)
    fully_active: dict[int, bool] = field(default_factory=dict)
    # Периоды, в которых версия когда-либо была активна: из них выбирают при активации (D140).
    scope_periods: dict[int, tuple[int, ...]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _VersionState:
    """Состояние версий страницы истории: читается одним набором запросов."""

    active: dict[int, tuple[int, ...]]
    activated: dict[int, tuple[int, ...]]
    closed_scope: dict[int, tuple[int, ...]]


@dataclass(frozen=True, slots=True)
class RestoredVersion:
    """Загрузка, которая станет активной в периоде после отката."""

    batch_id: int
    version_no: int
    original_filename: str | None
    applied_at: datetime | None
    status: str


@dataclass(frozen=True, slots=True)
class RollbackPreviewPeriod:
    """Период отката: что станет активным (`None` — данных за период не останется)."""

    period_id: int
    restores: RestoredVersion | None


@dataclass(frozen=True, slots=True)
class RollbackPreview:
    """Что сделает откат — по текущему состоянию версий, без изменений в БД."""

    batch_id: int
    can_rollback: bool
    rollback_block_reason: RollbackBlockReason | None
    periods: tuple[RollbackPreviewPeriod, ...]


@dataclass(frozen=True, slots=True)
class ActivationPreviewPeriod:
    """Период scope версии: что активно сейчас и что произойдёт."""

    period_id: int
    current: RestoredVersion | None
    already_active: bool
    closed: bool
    selected: bool


@dataclass(frozen=True, slots=True)
class ActivationPreview:
    """Что сделает активация версии — по текущему состоянию версий, без изменений в БД."""

    batch_id: int
    dataset_type: str
    version_no: int
    original_filename: str | None
    can_activate: bool
    activation_block_reason: ActivationBlockReason | None
    is_fully_active: bool
    supports_partial: bool
    periods: tuple[ActivationPreviewPeriod, ...]
    out_of_scope: tuple[int, ...] = ()

    @property
    def scope_periods(self) -> tuple[int, ...]:
        return tuple(item.period_id for item in self.periods)

    @property
    def selected_periods(self) -> tuple[int, ...]:
        return tuple(item.period_id for item in self.periods if item.selected)

    @property
    def closed_periods(self) -> tuple[int, ...]:
        """Закрытые периоды среди выбранных: именно они блокируют переключение."""
        return tuple(item.period_id for item in self.periods if item.selected and item.closed)

    @property
    def switching_periods(self) -> tuple[int, ...]:
        return tuple(
            item.period_id for item in self.periods if item.selected and not item.already_active
        )

    @property
    def no_op_periods(self) -> tuple[int, ...]:
        return tuple(
            item.period_id for item in self.periods if item.selected and item.already_active
        )


@dataclass(frozen=True, slots=True)
class ImportIssue:
    severity: str
    code: str
    message: str
    sheet: str | None
    row: int | None
    column: str | None
    value: str | None


@dataclass(frozen=True, slots=True)
class ActiveVersion:
    period_id: int
    batch_id: int


@dataclass(frozen=True, slots=True)
class ImportDetails:
    item: ImportItem
    validated_at: datetime | None
    applied_by: str | None
    unit: str | None
    plan_version: PlanVersionInfo | None
    can_apply: bool
    apply_block_reason: ApplyBlockReason | None
    can_rollback: bool
    rollback_block_reason: RollbackBlockReason | None
    can_activate: bool
    activation_block_reason: ActivationBlockReason | None
    is_fully_active: bool
    can_cancel: bool
    cancel_block_reason: CancelBlockReason | None
    can_delete_file: bool
    file_delete_block_reason: FileDeleteBlockReason | None
    summary: ImportSummary | None
    active_periods: tuple[int, ...]
    scope_periods: tuple[int, ...]
    replaced_versions: tuple[ActiveVersion, ...]
    closed_periods: tuple[int, ...]
    issues: tuple[ImportIssue, ...]


_ITEM_COLUMNS: Final = (
    "b.batch_id, b.dataset_type, b.status, b.source_system, b.year, b.version_no, "
    "b.period_from, b.period_to, b.file_name, b.uploaded_at, b.stored_path, b.file_deleted_at, "
    "coalesce(up.email, b.uploaded_by_email) AS uploaded_by_email, "
    "b.applied_at, b.rows_total, b.rows_valid, b.rows_rejected, b.rows_ignored_empty, "
    "coalesce(issues.errors, 0) AS errors, coalesce(issues.warnings, 0) AS warnings"
)
# Счётчики замечаний одним подзапросом на строку страницы: без N+1, по индексу batch_id.
_ITEM_JOINS: Final = (
    "FROM import_batch b "
    "LEFT JOIN app_user up ON up.user_id = b.uploaded_by "
    "LEFT JOIN LATERAL ("
    "  SELECT count(*) FILTER (WHERE e.severity = :error) AS errors, "
    "         count(*) FILTER (WHERE e.severity = :warning) AS warnings "
    "  FROM import_error e WHERE e.batch_id = b.batch_id"
    ") issues ON true"
)


def _item(row: Any) -> ImportItem:
    return ImportItem(
        batch_id=row.batch_id,
        dataset_type=row.dataset_type,
        status=row.status,
        source_system=row.source_system,
        year=row.year,
        version_no=row.version_no,
        period_from=row.period_from,
        period_to=row.period_to,
        original_filename=row.file_name,
        created_at=row.uploaded_at,
        created_by=row.uploaded_by_email,
        applied_at=row.applied_at,
        rows_total=row.rows_total,
        rows_valid=row.rows_valid,
        rows_rejected=row.rows_rejected,
        rows_ignored_empty=row.rows_ignored_empty,
        file_deleted=row.file_deleted_at is not None,
        errors=int(row.errors),
        warnings=int(row.warnings),
    )


@contextmanager
def observed_operation(
    operation: str, *, dataset_type: str | None, batch_id: int | None = None
) -> Iterator[dict[str, object]]:
    """Метрики и событие журнала `import_operation` одной операции администратора.

    В событии — операция, набор, номер загрузки, итог, тип ошибки и длительность. Имя файла,
    содержимое ячеек и email в него не попадают. Блок может дополнить поля события.
    """
    event: dict[str, object] = {
        "operation": operation,
        "dataset_type": dataset_type,
        "batch_id": batch_id,
    }
    label = dataset_type if dataset_type in DATASET_TYPES else metrics.UNKNOWN
    tracked: metrics.Operation | None = None
    try:
        with metrics.track_operation(
            metrics.IMPORT_OPERATIONS,
            metrics.IMPORT_DURATION,
            rejections=OPERATION_REJECTIONS,
            operation=operation,
            dataset_type=label,
        ) as tracked:
            yield event
    finally:
        if tracked is not None:
            logger.log(
                logging.ERROR if tracked.outcome == metrics.FAILURE else logging.INFO,
                "import_operation",
                extra={
                    "event_fields": {
                        **event,
                        "outcome": tracked.outcome,
                        "error_type": tracked.error_type,
                        "duration_ms": round(tracked.seconds * 1000, 1),
                    }
                },
            )


def rejection_error(exc: ImportRejected) -> Exception:
    """Отказ разбора до создания батча → ошибка приёма файла."""
    codes = {issue.code for issue in exc.issues}
    if codes & _TOO_LARGE_CODES:
        return ImportFileTooLargeError()
    if codes & _UNSUPPORTED_CODES:
        return ImportFileTypeUnsupportedError(exc.issues)
    return ImportFileRejectedError(exc.issues)


class AdminImportService:
    def __init__(
        self,
        engine: Engine,
        imports: ImportService,
        file_storage: storage.FileStorage,
        *,
        max_file_size_bytes: int,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._engine = engine
        self._imports = imports
        self._storage = file_storage
        self._max_file_size_bytes = max_file_size_bytes
        self._clock = clock

    @classmethod
    def from_settings(cls, engine: Engine, settings: Settings) -> "AdminImportService":
        file_storage = storage.LocalFileStorage(settings.import_storage_dir)
        return cls(
            engine,
            ImportService(engine, file_storage, build_limits(settings)),
            file_storage,
            max_file_size_bytes=settings.import_max_file_size_bytes,
        )

    # --- справочная информация ------------------------------------------------------------

    def catalog(self) -> DatasetCatalog:
        """Наборы данных из канонического списка и спецификаций шаблонов, версии планов."""
        with snapshot_connection(self._engine) as connection:
            versions = connection.execute(
                text("SELECT code, name, year, status FROM plan_version ORDER BY year DESC, code")
            ).all()
            years = connection.execute(
                text("SELECT DISTINCT year FROM dim_period ORDER BY year")
            ).scalars()
        return DatasetCatalog(
            datasets=tuple(
                DatasetInfo(
                    dataset_type=dataset_type,
                    title=spec.get_template(dataset_type).sheet_title,
                    requires_plan_version=dataset_type in PLAN_VERSION_DATASETS,
                    requires_year=dataset_type in EXPLICIT_YEAR_DATASETS,
                    supports_partial_periods=activation.supports_partial(dataset_type),
                    can_apply=dataset_type not in APPLY_PENDING_CONFIRMATION,
                )
                for dataset_type in DATASET_TYPES
            ),
            plan_versions=tuple(
                PlanVersionInfo(code=row.code, name=row.name, year=row.year, status=row.status)
                for row in versions
            ),
            max_file_size_bytes=self._max_file_size_bytes,
            years=tuple(years),
        )

    def template(self, dataset_type: str) -> tuple[str, bytes]:
        """Файл шаблона с актуальными справочниками: имя фиксировано, не из запроса."""
        with snapshot_connection(self._engine) as connection:
            references = load_reference_data(connection)
        content = generator.render_template(dataset_type, references, generated_at=self._clock())
        return generator.template_file_name(dataset_type), content

    # --- история ------------------------------------------------------------------------------

    def list_imports(
        self,
        *,
        limit: int,
        offset: int,
        dataset_type: str | None = None,
        status: str | None = None,
        year: int | None = None,
    ) -> ImportPage:
        """Страница истории: число и страница — два запроса в одном снимке, без N+1."""
        conditions: list[str] = []
        params: dict[str, Any] = {
            "limit": min(limit, MAX_PAGE_SIZE),
            "offset": offset,
            "error": SEVERITY_ERROR,
            "warning": SEVERITY_WARNING,
        }
        for column, value in (("dataset_type", dataset_type), ("status", status), ("year", year)):
            if value is not None:
                conditions.append(f"b.{column} = :{column}")
                params[column] = value
        where = f"WHERE {' AND '.join(conditions)} " if conditions else ""

        with snapshot_connection(self._engine) as connection:
            total = connection.execute(
                text(f"SELECT count(*) FROM import_batch b {where}"), params
            ).scalar_one()
            rows = connection.execute(
                text(
                    f"SELECT {_ITEM_COLUMNS} {_ITEM_JOINS} {where}"
                    "ORDER BY b.uploaded_at DESC, b.batch_id DESC LIMIT :limit OFFSET :offset"
                ),
                params,
            ).all()
            items = tuple(_item(row) for row in rows)
            state = self._version_state(connection, items)
            reasons = self._rollback_reasons(items, state)
            activation_reasons = self._activation_reasons(items, state)
            active_map = {item.batch_id: state.active.get(item.batch_id, ()) for item in items}
            fully_active = {
                item.batch_id: bool(state.activated.get(item.batch_id))
                and set(state.active.get(item.batch_id, ()))
                == set(state.activated.get(item.batch_id, ()))
                for item in items
            }
        return ImportPage(
            items=items,
            total=int(total),
            rollback_block_reasons=reasons,
            activation_block_reasons=activation_reasons,
            cancel_block_reasons={item.batch_id: _cancel_block_reason(item) for item in items},
            active_periods=active_map,
            fully_active=fully_active,
            scope_periods={item.batch_id: state.activated.get(item.batch_id, ()) for item in items},
        )

    def _closed_scope_periods(
        self,
        connection: Connection,
        items: Sequence[ImportItem],
        scope_periods: dict[int, tuple[int, ...]],
    ) -> dict[int, tuple[int, ...]]:
        """Закрытые периоды во всём scope версии — пакетно, без запроса на строку."""
        tracked = [
            item
            for item in items
            if periods.tracks_status(item.dataset_type) and scope_periods.get(item.batch_id)
        ]
        if not tracked:
            return {}
        rows = connection.execute(
            text(
                "SELECT dataset_type, period_id FROM period_data_status "
                "WHERE status = :closed AND dataset_type = ANY(:datasets) "
                "  AND period_id = ANY(:periods)"
            ),
            {
                "closed": periods.CLOSED,
                "datasets": sorted({item.dataset_type for item in tracked}),
                "periods": sorted(
                    {period for item in tracked for period in scope_periods[item.batch_id]}
                ),
            },
        ).all()
        closed_by_dataset: dict[str, set[int]] = {}
        for row in rows:
            closed_by_dataset.setdefault(row.dataset_type, set()).add(row.period_id)
        return {
            item.batch_id: tuple(
                sorted(
                    period
                    for period in scope_periods[item.batch_id]
                    if period in closed_by_dataset.get(item.dataset_type, set())
                )
            )
            for item in tracked
        }

    def _version_state(
        self, connection: Connection, items: Sequence[ImportItem]
    ) -> "_VersionState":
        """Состояние версий страницы: активные и активированные периоды и закрытые среди них.

        Читается один раз для всех загрузок, статус которых допускает активацию (в него входят
        и все откатываемые), поэтому число запросов не зависит от размера страницы.
        """
        candidates = [
            item
            for item in items
            if item.status in activation.ACTIVATABLE_STATUSES
            and item.source_system == SOURCE_SYSTEM_EXCEL
        ]
        ids = [item.batch_id for item in candidates]
        active = versioning.active_periods_by_batch(connection, ids)
        activated = versioning.activated_periods_by_batch(connection, ids)
        closed = self._closed_scope_periods(connection, candidates, activated)
        return _VersionState(active=active, activated=activated, closed_scope=closed)

    def _rollback_reasons(
        self, items: Sequence[ImportItem], state: "_VersionState"
    ) -> dict[int, RollbackBlockReason | None]:
        """Можно ли откатить каждую загрузку страницы — те же правила, что в деталях.

        Откат смотрит на закрытые периоды среди активных: активные всегда входят в scope,
        поэтому закрытые берутся из общего состояния без отдельного запроса.
        """
        return {
            item.batch_id: _rollback_block_reason(
                item,
                state.active.get(item.batch_id, ()),
                state.activated.get(item.batch_id, ()),
                tuple(
                    period
                    for period in state.closed_scope.get(item.batch_id, ())
                    if period in set(state.active.get(item.batch_id, ()))
                ),
            )
            for item in items
        }

    def _activation_reasons(
        self, items: Sequence[ImportItem], state: "_VersionState"
    ) -> dict[int, ActivationBlockReason | None]:
        """Можно ли активировать каждую версию страницы: проверяется весь её scope."""
        return {
            item.batch_id: _activation_block_reason(
                item,
                state.activated.get(item.batch_id, ()),
                state.closed_scope.get(item.batch_id, ()),
            )
            for item in items
        }

    # --- детали -------------------------------------------------------------------------------

    def download_original(self, batch_id: int) -> tuple[str, bytes]:
        """Сохранённый оригинал, без повторного экспорта или изменения применённых данных."""
        with snapshot_connection(self._engine) as connection:
            row = connection.execute(
                text(
                    "SELECT source_system, file_name, stored_path, file_deleted_at, file_sha256 "
                    "FROM import_batch WHERE batch_id = :batch_id"
                ),
                {"batch_id": batch_id},
            ).one_or_none()
        if row is None:
            raise BatchNotFoundError(batch_id)
        if (
            row.source_system != SOURCE_SYSTEM_EXCEL
            or row.file_deleted_at is not None
            or not row.stored_path
            or not row.file_name
        ):
            raise ImportFileUnavailableError()
        try:
            payload = self._storage.read(row.stored_path)
        except (OSError, storage.StorageKeyError) as exc:
            raise ImportFileUnavailableError() from exc
        if hashlib.sha256(payload).hexdigest() != row.file_sha256:
            raise ImportFileUnavailableError()
        return row.file_name, payload

    def get_import(self, batch_id: int) -> ImportDetails:
        with snapshot_connection(self._engine) as connection:
            row = connection.execute(
                text(
                    f"SELECT {_ITEM_COLUMNS}, b.validated_at, b.unit, b.plan_version_id, "
                    "       coalesce(ap.email, b.applied_by_email) AS applied_by_email, "
                    "       pv.code AS plan_code, pv.name AS plan_name, pv.year AS plan_year, "
                    "       pv.status AS plan_status "
                    f"{_ITEM_JOINS} "
                    "LEFT JOIN app_user ap ON ap.user_id = b.applied_by "
                    "LEFT JOIN plan_version pv ON pv.plan_version_id = b.plan_version_id "
                    "WHERE b.batch_id = :batch_id"
                ),
                {"batch_id": batch_id, "error": SEVERITY_ERROR, "warning": SEVERITY_WARNING},
            ).one_or_none()
            if row is None:
                raise BatchNotFoundError(batch_id)
            item = _item(row)
            issues = self._issues(connection, batch_id)
            active = versioning.active_periods(connection, batch_id)
            activated = versioning.activated_periods(connection, batch_id)
            preview = self._summary(item, row.stored_path)
            replaced = (
                self._current_versions(connection, item, row.plan_version_id, preview)
                if item.status == lifecycle.VALIDATED
                else ()
            )
            closed = self._closed_periods(connection, item, preview, active)
            # Закрытые периоды всего scope версии: активация переключает его целиком.
            closed_scope = self._closed_periods(connection, item, None, activated)

        apply_reason = _apply_block_reason(item, closed)
        rollback_reason = _rollback_block_reason(item, active, activated, closed)
        activation_reason = _activation_block_reason(item, activated, closed_scope)
        cancel_reason = _cancel_block_reason(item)
        file_delete_reason = _file_delete_block_reason(item)
        return ImportDetails(
            item=item,
            validated_at=row.validated_at,
            applied_by=row.applied_by_email,
            unit=row.unit,
            plan_version=(
                None
                if row.plan_code is None
                else PlanVersionInfo(
                    code=row.plan_code,
                    name=row.plan_name,
                    year=row.plan_year,
                    status=row.plan_status,
                )
            ),
            can_apply=apply_reason is None,
            apply_block_reason=apply_reason,
            can_rollback=rollback_reason is None,
            rollback_block_reason=rollback_reason,
            can_activate=activation_reason is None,
            activation_block_reason=activation_reason,
            is_fully_active=bool(activated) and set(active) == set(activated),
            can_cancel=cancel_reason is None,
            cancel_block_reason=cancel_reason,
            can_delete_file=file_delete_reason is None,
            file_delete_block_reason=file_delete_reason,
            summary=preview,
            active_periods=active,
            scope_periods=activated,
            replaced_versions=replaced,
            closed_periods=closed,
            issues=issues,
        )

    def rollback_preview(self, batch_id: int) -> RollbackPreview:
        """Что сделает откат: какая версия станет активной в каждом периоде.

        Используется та же функция `versioning.previous_active_batch`, по которой откат
        выбирает восстанавливаемую версию, в read-only снимке — поэтому предпросмотр
        совпадает с результатом отката, пока версии в эти периоды никто не менял. Если откат
        запрещён, периоды не вычисляются: причина та же, что в деталях загрузки.
        """
        with snapshot_connection(self._engine) as connection:
            row = connection.execute(
                text(
                    f"SELECT {_ITEM_COLUMNS}, b.plan_version_id {_ITEM_JOINS} "
                    "WHERE b.batch_id = :batch_id"
                ),
                {"batch_id": batch_id, "error": SEVERITY_ERROR, "warning": SEVERITY_WARNING},
            ).one_or_none()
            if row is None:
                raise BatchNotFoundError(batch_id)
            item = _item(row)
            active = versioning.active_periods(connection, batch_id)
            activated = versioning.activated_periods(connection, batch_id)
            closed = self._closed_periods(connection, item, None, active)
            reason = _rollback_block_reason(item, active, activated, closed)
            if reason is not None:
                return RollbackPreview(batch_id, False, reason, ())
            restored = {
                period: versioning.previous_active_batch(
                    connection,
                    dataset_type=item.dataset_type,
                    plan_version_id=row.plan_version_id,
                    period_id=period,
                    batch_id=batch_id,
                )
                for period in active
            }
            versions = self._restored_versions(
                connection, {value for value in restored.values() if value is not None}
            )
        return RollbackPreview(
            batch_id,
            True,
            None,
            tuple(
                RollbackPreviewPeriod(
                    period_id=period,
                    restores=None if previous is None else versions[previous],
                )
                for period, previous in restored.items()
            ),
        )

    def _restored_versions(
        self, connection: Connection, batch_ids: set[int]
    ) -> dict[int, RestoredVersion]:
        if not batch_ids:
            return {}
        rows = connection.execute(
            text(
                "SELECT batch_id, version_no, file_name, applied_at, status FROM import_batch "
                "WHERE batch_id = ANY(:batch_ids)"
            ),
            {"batch_ids": sorted(batch_ids)},
        ).all()
        return {
            row.batch_id: RestoredVersion(
                batch_id=row.batch_id,
                version_no=row.version_no,
                original_filename=row.file_name,
                applied_at=row.applied_at,
                status=row.status,
            )
            for row in rows
        }

    def _issues(self, connection: Connection, batch_id: int) -> tuple[ImportIssue, ...]:
        # Сохраняется не более 1000 замечаний (+ отметка об обрезке): страница не нужна.
        rows = connection.execute(
            text(
                "SELECT severity, error_code, message, sheet, row_no, column_name, raw_value "
                "FROM import_error WHERE batch_id = :batch_id "
                "ORDER BY CASE severity WHEN 'ERROR' THEN 0 WHEN 'WARNING' THEN 1 ELSE 2 END, id"
            ),
            {"batch_id": batch_id},
        ).all()
        return tuple(
            ImportIssue(
                severity=row.severity,
                code=row.error_code,
                message=row.message,
                sheet=row.sheet,
                row=row.row_no,
                column=row.column_name,
                value=row.raw_value,
            )
            for row in rows
        )

    def _summary(self, item: ImportItem, stored_path: str | None) -> ImportSummary | None:
        """Сводка проверенного файла шаблона; у исторических и отклонённых загрузок её нет."""
        if item.source_system != SOURCE_SYSTEM_EXCEL or stored_path is None:
            return None
        try:
            key = storage.sibling_key(stored_path, SUMMARY_FILE_NAME)
            return from_json(self._storage.read(key))
        except FileNotFoundError:
            return None
        except (OSError, storage.StorageKeyError, SummaryFormatError) as exc:
            logger.warning("import summary unavailable: batch=%s reason=%s", item.batch_id, exc)
            return None

    def _covered(
        self, item: ImportItem, preview: ImportSummary | None
    ) -> tuple[str, dict[str, Any]]:
        """Условие на покрытые периоды: точный список из сводки или диапазон батча."""
        if preview is not None:
            return "period_id = ANY(:periods)", {"periods": list(preview.periods)}
        return (
            "period_id BETWEEN :period_from AND :period_to",
            {"period_from": item.period_from, "period_to": item.period_to},
        )

    def _current_versions(
        self,
        connection: Connection,
        item: ImportItem,
        plan_version_id: int | None,
        preview: ImportSummary | None,
    ) -> tuple[ActiveVersion, ...]:
        """Активные версии, которые заменит применение проверенной загрузки."""
        condition, params = self._covered(item, preview)
        rows = connection.execute(
            text(
                "SELECT period_id, batch_id FROM dataset_version_active "
                "WHERE dataset_type = :dataset_type "
                "  AND plan_version_id IS NOT DISTINCT FROM :plan_version_id "
                f"  AND {condition} ORDER BY period_id"
            ),
            {"dataset_type": item.dataset_type, "plan_version_id": plan_version_id, **params},
        ).all()
        return tuple(ActiveVersion(period_id=row.period_id, batch_id=row.batch_id) for row in rows)

    def _closed_periods(
        self,
        connection: Connection,
        item: ImportItem,
        preview: ImportSummary | None,
        active: Sequence[int],
    ) -> tuple[int, ...]:
        """Закрытые периоды, которые затронет применение (VALIDATED) или откат (активные)."""
        if not periods.tracks_status(item.dataset_type):
            return ()
        if item.status == lifecycle.VALIDATED:
            condition, params = self._covered(item, preview)
        elif active:
            condition, params = "period_id = ANY(:periods)", {"periods": list(active)}
        else:
            return ()
        rows = connection.execute(
            text(
                "SELECT period_id FROM period_data_status "
                "WHERE dataset_type = :dataset_type AND status = :closed "
                f"  AND {condition} ORDER BY period_id"
            ),
            {"dataset_type": item.dataset_type, "closed": periods.CLOSED, **params},
        ).scalars()
        return tuple(rows)

    # --- изменения ----------------------------------------------------------------------------

    def upload(
        self,
        actor: AuthPrincipal,
        *,
        payload: bytes,
        file_name: str,
        dataset_type: str,
        plan_version: PlanVersionRequest | None = None,
        limits_year: int | None = None,
    ) -> ImportDetails:
        """Загрузка и проверка без применения: активные версии не меняются.

        `limits_year` — год, выбранный пользователем для загрузки лимитов (D145).
        """
        with observed_operation("upload", dataset_type=dataset_type) as event:
            if len(payload) > self._max_file_size_bytes:
                raise ImportFileTooLargeError()
            try:
                outcome = self._imports.import_payload(
                    payload,
                    file_name=file_name,
                    expected_dataset_type=dataset_type,
                    plan_version=plan_version,
                    limits_year=limits_year,
                    actor_email=actor.email,
                    apply=False,
                    reject_duplicates=True,
                )
            except ImportRejected as exc:
                raise rejection_error(exc) from exc
            event["batch_id"] = outcome.batch_id
            details = self.get_import(outcome.batch_id)
            item = details.item
            event.update(status=item.status, errors=item.errors, warnings=item.warnings)
        if item.dataset_type in DATASET_TYPES:
            issues = metrics.IMPORT_VALIDATION_ISSUES
            issues.labels(dataset_type=item.dataset_type, severity=SEVERITY_ERROR).inc(item.errors)
            issues.labels(dataset_type=item.dataset_type, severity=SEVERITY_WARNING).inc(
                item.warnings
            )
        return details

    def apply(
        self,
        actor: AuthPrincipal,
        batch_id: int,
        *,
        selected_periods: Sequence[int] | None = None,
    ) -> ImportDetails:
        """Применяет проверенную загрузку; `selected_periods` — месяцы актуализации (D150).

        Дату актуализации этих месяцев ставит само применение по серверному времени (D156):
        отдельно её никто не вводит.
        """
        batch = self._batch_origin(batch_id)
        dataset_type = None if batch is None else batch.dataset_type
        with observed_operation("apply", dataset_type=dataset_type, batch_id=batch_id):
            self._imports.apply_validated_batch(
                batch_id,
                actor_email=actor.email,
                selected_periods=selected_periods,
            )
            return self.get_import(batch_id)

    def delete_file(self, actor: AuthPrincipal, batch_id: int) -> tuple[bool, ImportDetails]:
        """Удаляет оригинал файла загрузки (D149). Возвращает (изменилось, детали)."""
        batch = self._batch_origin(batch_id)
        dataset_type = None if batch is None else batch.dataset_type
        with observed_operation("delete_file", dataset_type=dataset_type, batch_id=batch_id):
            if batch is None:
                raise BatchNotFoundError(batch_id)
            if batch.source_system != SOURCE_SYSTEM_EXCEL:
                raise ImportFileUnavailableError(
                    f"загрузка {batch_id} создана не из шаблона: файла в хранилище нет"
                )
            result = self._imports.delete_stored_file(batch_id, actor_email=actor.email)
            return result.changed, self.get_import(batch_id)

    def rollback(self, actor: AuthPrincipal, batch_id: int, *, reason: str) -> ImportDetails:
        batch = self._batch_origin(batch_id)
        dataset_type = None if batch is None else batch.dataset_type
        with observed_operation("rollback", dataset_type=dataset_type, batch_id=batch_id):
            if batch is None:
                raise BatchNotFoundError(batch_id)
            if batch.source_system != SOURCE_SYSTEM_EXCEL:
                # Исторические загрузки — базовая линия начальной миграции: откат только CLI
                # (D82).
                raise ImportRollbackNotAllowedError("загрузка создана не из шаблона")
            self._imports.rollback_import(batch_id, reason=reason, actor_email=actor.email)
            return self.get_import(batch_id)

    def activation_preview(
        self, batch_id: int, *, periods: Sequence[int] | None = None
    ) -> ActivationPreview:
        """Что сделает активация версии: где она станет активной и что вытеснит (D138, D140).

        Только чтение. Scope, выбор периодов и блокировки считает та же функция, по которой
        действует активация, поэтому предпросмотр совпадает с результатом, пока версии никто
        не менял. `periods = None` — весь scope версии.
        """
        with snapshot_connection(self._engine) as connection:
            row = connection.execute(
                text(f"SELECT {_ITEM_COLUMNS} {_ITEM_JOINS} WHERE b.batch_id = :batch_id"),
                {"batch_id": batch_id, "error": SEVERITY_ERROR, "warning": SEVERITY_WARNING},
            ).one_or_none()
            if row is None:
                raise BatchNotFoundError(batch_id)
            item = _item(row)
            plan = activation.plan(connection, batch_id, selected=periods)
            reason = _preview_block_reason(item, plan)
            versions = self._restored_versions(
                connection,
                {entry.current_batch_id for entry in plan.periods if entry.current_batch_id},
            )
        return ActivationPreview(
            batch_id=batch_id,
            dataset_type=item.dataset_type,
            version_no=item.version_no,
            original_filename=item.original_filename,
            can_activate=reason is None,
            activation_block_reason=reason,
            is_fully_active=plan.is_fully_active,
            supports_partial=activation.supports_partial(item.dataset_type),
            periods=tuple(
                ActivationPreviewPeriod(
                    period_id=entry.period_id,
                    current=versions.get(entry.current_batch_id or -1),
                    already_active=entry.already_active,
                    closed=entry.closed,
                    selected=entry.selected,
                )
                for entry in plan.periods
            ),
            out_of_scope=plan.out_of_scope,
        )

    def activate(
        self, actor: AuthPrincipal, batch_id: int, *, periods: Sequence[int] | None = None
    ) -> tuple[activation.ActivationResult, ImportDetails]:
        """Делает сохранённую версию активной в выбранных периодах (D140).

        `periods = None` — весь scope версии, как в 2.5B. Возвращает итог активации и свежую
        карточку загрузки.
        """
        batch = self._batch_origin(batch_id)
        dataset_type = None if batch is None else batch.dataset_type
        with observed_operation("activate", dataset_type=dataset_type, batch_id=batch_id):
            if batch is None:
                raise BatchNotFoundError(batch_id)
            if batch.source_system != SOURCE_SYSTEM_EXCEL:
                # Та же политика, что у отката: исторические загрузки переключает только CLI,
                # но код ответа — свой (`UNSUPPORTED_SOURCE` активации, а не отката).
                raise activation.BatchNotActivatableError("загрузка создана не из шаблона")
            result = self._imports.activate_version(
                batch_id, periods=periods, actor_email=actor.email
            )
            return result, self.get_import(batch_id)

    def cancel(self, actor: AuthPrincipal, batch_id: int) -> tuple[bool, bool, ImportDetails]:
        """Отменяет непринятую загрузку. Возвращает (изменилось, файл удалён, детали)."""
        batch = self._batch_origin(batch_id)
        dataset_type = None if batch is None else batch.dataset_type
        with observed_operation("cancel", dataset_type=dataset_type, batch_id=batch_id):
            if batch is None:
                raise BatchNotFoundError(batch_id)
            if batch.source_system != SOURCE_SYSTEM_EXCEL:
                # Начальная миграция отменяется только доверенным CLI.
                raise cancellation.CancellationError("загрузка создана не из шаблона")
            result = self._imports.cancel_import(batch_id, actor_email=actor.email)
            return result.changed, result.file_removed, self.get_import(batch_id)

    def _batch_origin(self, batch_id: int) -> Any:
        """Набор и источник загрузки (не меняются после создания); `None`, если её нет."""
        with self._engine.connect() as connection:
            return connection.execute(
                text(
                    "SELECT dataset_type, source_system FROM import_batch "
                    "WHERE batch_id = :batch_id"
                ),
                {"batch_id": batch_id},
            ).one_or_none()


def _apply_block_reason(item: ImportItem, closed: Sequence[int]) -> ApplyBlockReason | None:
    if item.status == lifecycle.VALIDATION_FAILED:
        return "HAS_ERRORS"
    if item.status != lifecycle.VALIDATED:
        return "STATUS"
    if item.errors:
        return "HAS_ERRORS"
    if item.dataset_type in APPLY_PENDING_CONFIRMATION:
        return "PENDING_BUSINESS_CONFIRMATION"
    if item.source_system != SOURCE_SYSTEM_EXCEL:
        return "UNSUPPORTED_SOURCE"
    # Применение перечитывает оригинал: без файла подтвердить содержимое нечем (D149).
    if item.file_deleted:
        return "FILE_DELETED"
    if closed:
        return "PERIOD_CLOSED"
    return None


def _file_delete_block_reason(item: ImportItem) -> FileDeleteBlockReason | None:
    """Удалять нечего: файла не было или он уже удалён (D149)."""
    if item.source_system != SOURCE_SYSTEM_EXCEL:
        return "UNSUPPORTED_SOURCE"
    if item.file_deleted:
        return "NO_FILE"
    return None


def _preview_block_reason(
    item: ImportItem, plan: activation.ActivationPlan
) -> ActivationBlockReason | None:
    """Вердикт предпросмотра: сначала политика Admin API, затем причина доменного плана."""
    if item.status not in activation.ACTIVATABLE_STATUSES:
        return "STATUS"
    if item.source_system != SOURCE_SYSTEM_EXCEL:
        return "UNSUPPORTED_SOURCE"
    return plan.block_reason


def _activation_block_reason(
    item: ImportItem,
    activated: Sequence[int],
    closed_scope: Sequence[int],
) -> ActivationBlockReason | None:
    """Те же правила, что проверяет `activation.activate_batch`, плюс политика источника."""
    if item.status not in activation.ACTIVATABLE_STATUSES:
        return "STATUS"
    if item.source_system != SOURCE_SYSTEM_EXCEL:
        return "UNSUPPORTED_SOURCE"
    if not activated:
        return "NEVER_APPLIED"
    if closed_scope:
        return "PERIOD_CLOSED"
    return None


def _cancel_block_reason(item: ImportItem) -> CancelBlockReason | None:
    """Почему загрузку нельзя отменить; `None` — можно."""
    reason = cancellation.block_reason(item.status)
    if reason is not None:
        return reason
    if item.source_system != SOURCE_SYSTEM_EXCEL:
        return "UNSUPPORTED_SOURCE"
    return None


def _rollback_block_reason(
    item: ImportItem,
    active: Sequence[int],
    activated: Sequence[int],
    closed: Sequence[int],
) -> RollbackBlockReason | None:
    """Те же правила, что проверяет `rollback.rollback_batch`, плюс политика источника."""
    if item.status == lifecycle.SUPERSEDED:
        return "NOT_LATEST_VERSION"
    if item.status != lifecycle.APPLIED:
        return "STATUS"
    if item.source_system != SOURCE_SYSTEM_EXCEL:
        return "UNSUPPORTED_SOURCE"
    if set(active) != set(activated):
        return "NOT_LATEST_VERSION"
    if closed:
        return "PERIOD_CLOSED"
    return None
