"""Контракт `/api/v1/admin/imports` (этап 11, D78–D83).

Наборы данных и статусы — канонические списки модели (`DATASET_TYPES`, `BATCH_STATUSES`).
В ответах нет путей хранилища, SHA256, содержимого файла и строк данных: только метаданные,
счётчики, замечания валидации и агрегированная сводка. Деньги — строки с двумя знаками (D48).
"""

from datetime import date, datetime
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.v1.schemas.dashboard import Money, Period
from app.models.dimensions import LIMIT_SECTIONS, PLAN_VERSION_STATUSES
from app.models.imports import BATCH_STATUSES, DATASET_TYPES, ERROR_SEVERITIES
from app.services.imports.admin.service import (
    ActivationBlockReason,
    ApplyBlockReason,
    CancelBlockReason,
    FileDeleteBlockReason,
    RollbackBlockReason,
)
from app.services.imports.application.summary import Dimension as SummaryDimension
from app.services.imports.application.summary import Measure as SummaryMeasure

DatasetType = Literal[DATASET_TYPES]  # type: ignore[valid-type]
BatchStatus = Literal[BATCH_STATUSES]  # type: ignore[valid-type]
Severity = Literal[ERROR_SEVERITIES]  # type: ignore[valid-type]
PlanVersionStatus = Literal[PLAN_VERSION_STATUSES]  # type: ignore[valid-type]
LimitSection = Literal[LIMIT_SECTIONS]  # type: ignore[valid-type]
MappingStatus = Literal["CONFIRMED", "UNCONFIRMED", "MISSING"]

MAX_REASON_LENGTH = 500
MAX_PLAN_VERSION_NAME_LENGTH = 200
PLAN_VERSION_CODE_PATTERN = r"^[A-Z][A-Z0-9_]*$"

# Границы календаря `dim_period`; те же, что у Dashboard.
YEAR_MIN: Final = 2000
YEAR_MAX: Final = 2100

PlanVersionCode = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=64, pattern=PLAN_VERSION_CODE_PATTERN),
    Field(examples=["PLAN_2027_V1"]),
]
PlanVersionName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_PLAN_VERSION_NAME_LENGTH),
    Field(examples=["План 2027"]),
]


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class ImportDataset(_Strict):
    dataset_type: DatasetType
    title: str
    requires_plan_version: bool = Field(description="Нужна версия плана (FIN_PLAN)")
    requires_year: bool = Field(
        default=False, description="Год загрузки выбирает пользователь (LIMITS_INPUT)"
    )
    supports_partial_periods: bool = Field(
        default=False,
        description="Данные можно актуализировать за выбранные месяцы; иначе — только целиком",
    )
    can_apply: bool = Field(description="false — загрузка и проверка без применения (лимиты)")


class PlanVersion(_Strict):
    code: str
    name: str
    year: int
    status: PlanVersionStatus


class ImportCatalog(_Strict):
    datasets: list[ImportDataset]
    plan_versions: list[PlanVersion]
    max_file_size_bytes: int
    years: list[int] = Field(default=[], description="Годы календаря для выбора года загрузки")


class ImportCounts(_Strict):
    source_rows: int = Field(description="Строк данных в файле")
    accepted_rows: int = Field(description="Строк прошли проверку")
    rejected_rows: int = Field(description="Строк с ошибками")
    skipped_rows: int = Field(description="Пустых строк между данными")
    errors: int = Field(description="Сохранённых замечаний ERROR")
    warnings: int = Field(description="Сохранённых замечаний WARNING")


class ImportListItem(_Strict):
    batch_id: int
    #: Оригинал файла удалён из хранилища; загрузка и её история остаются (D149).
    file_deleted: bool = False
    dataset_type: DatasetType
    status: BatchStatus
    source_system: str = Field(examples=["EXCEL"])
    original_filename: str | None
    created_at: datetime
    created_by: str | None = Field(description="Email загрузившего; null — CLI или миграция")
    applied_at: datetime | None
    year: int
    version_no: int
    period_from: Period
    period_to: Period
    counts: ImportCounts


class ImportHistoryItem(ImportListItem):
    """Строка истории версий: откат, активация и отмена — те же правила, что в деталях."""

    can_rollback: bool
    rollback_block_reason: RollbackBlockReason | None
    active_periods: list[Period] = Field(description="Периоды, где версия активна сейчас")
    scope_periods: list[Period] = Field(
        description="Периоды, где версия когда-либо была активна: из них выбирают при активации"
    )
    is_fully_active: bool = Field(description="Версия активна во всём своём scope")
    can_activate: bool = Field(description="Версию можно сделать активной без повторной загрузки")
    activation_block_reason: ActivationBlockReason | None
    can_cancel: bool = Field(description="Непринятую загрузку можно отменить")
    cancel_block_reason: CancelBlockReason | None


class ImportList(_Strict):
    items: list[ImportHistoryItem]
    total: int
    limit: int
    offset: int


class RestoredVersion(_Strict):
    batch_id: int
    version_no: int
    original_filename: str | None
    applied_at: datetime | None
    status: BatchStatus


class RollbackPreviewPeriod(_Strict):
    period: Period
    restores: RestoredVersion | None = Field(
        description="Загрузка, которая станет активной; null — данных за период не останется"
    )


class RollbackPreview(_Strict):
    """Что сделает откат по текущему состоянию версий; периоды — только если откат возможен."""

    batch_id: int
    can_rollback: bool
    rollback_block_reason: RollbackBlockReason | None
    periods: list[RollbackPreviewPeriod]


class ActivationPreviewPeriod(_Strict):
    period: Period
    current: RestoredVersion | None = Field(
        description="Версия, активная сейчас; null — активной версии в периоде нет"
    )
    already_active: bool = Field(description="Версия уже активна в этом периоде")
    closed: bool = Field(description="Период закрыт: активация запрещена целиком")
    selected: bool = Field(description="Период входит в выбор (без выбора — весь scope версии)")


class ActivationPreview(_Strict):
    """Что сделает активация версии; данные не меняются (D138, D140)."""

    batch_id: int
    dataset_type: DatasetType
    version_no: int
    original_filename: str | None
    can_activate: bool
    activation_block_reason: ActivationBlockReason | None
    is_fully_active: bool
    supports_partial: bool = Field(
        description="Можно ли выбирать отдельные периоды (у годовых наборов — нет)"
    )
    periods: list[ActivationPreviewPeriod] = Field(
        description="Весь scope версии; выбранные периоды помечены `selected`"
    )
    scope_periods: list[Period] = Field(description="Периоды, где версия когда-либо была активна")
    selected_periods: list[Period] = Field(description="Выбранные периоды активации")
    switching_periods: list[Period] = Field(description="Выбранные периоды, которые переключатся")
    no_op_periods: list[Period] = Field(description="Выбранные периоды, где версия уже активна")
    closed_periods: list[Period] = Field(
        description="Закрытые периоды среди выбранных: их нужно переоткрыть отдельной операцией"
    )
    out_of_scope: list[Period] = Field(description="Запрошенные периоды вне scope версии")


class ActivationRequest(_Strict):
    """Выбор периодов активации (D140); без тела переключается весь scope версии."""

    periods: list[Period] | None = Field(
        default=None,
        min_length=1,
        max_length=12,
        description="Месяцы выбора, например ['2026-04', '2026-05']; null — весь scope версии",
    )


class ApplyRequest(_Strict):
    """Выбор месяцев актуализации (D150); без тела применяется вся область файла.

    Даты здесь нет: её ставит само применение по серверному времени (D156).
    """

    periods: list[Period] | None = Field(
        default=None,
        min_length=1,
        max_length=12,
        description=(
            "Месяцы, которые актуализирует загрузка, например ['2026-01', '2026-02']; "
            "null — вся область файла. Остальные месяцы остаются на своих версиях"
        ),
    )


class FileDeletionResult(_Strict):
    """Итог удаления файла: `changed = false` — удалять было нечего (D149)."""

    changed: bool
    details: "ImportDetails"


class ActivationResult(_Strict):
    """Итог активации: `changed = false` — выбранные периоды уже были активны."""

    changed: bool
    selected_periods: list[Period] = Field(description="Периоды, которые были выбраны")
    periods: list[Period] = Field(description="Периоды, в которых версия стала активной")
    no_op_periods: list[Period] = Field(
        description="Выбранные периоды, где версия уже была активна"
    )
    opened_periods: list[Period] = Field(description="Периоды, перешедшие NO_DATA → OPEN")
    details: "ImportDetails"


class CancellationResult(_Strict):
    """Итог отмены: `changed = false` — загрузка уже была отменена."""

    changed: bool
    file_removed: bool
    details: "ImportDetails"


class ImportIssue(_Strict):
    severity: Severity
    code: str
    message: str
    sheet: str | None
    row: int | None
    column: str | None
    value: str | None = Field(description="Исходное значение ячейки, обрезанное")


class SummaryLine(_Strict):
    label: str | None = Field(description="Группа / группа персонала / площадка / статья")
    amount_rub: Money | None
    values: int


class LimitArticlePreview(_Strict):
    code: str
    name: str
    section: LimitSection | None
    gge_group: str | None = Field(description="Группа ГГЭ статьи; null — у статьи нет ГГЭ")
    budget_rub: Money | None = Field(description="null — бюджет не задан (не ноль)")
    historical_actual_rub: Money | None = Field(description="null — не предоставлен (не ноль)")
    historical_actual_as_of: date | None
    note: str | None
    mapping_status: MappingStatus = Field(
        description="Маппинг статьи на категории на дату актуальности (D114)"
    )
    categories: list[str] = Field(description="Категории BI, из которых будет считаться факт")


class GgeGroupPreview(_Strict):
    code: str
    name: str
    limit_rub: Money = Field(description="Лимит ГГЭ в текущих ценах, с которым сравнивается факт")
    adjustment_rub: Money | None = Field(description="Корректировка источника, уже учтённая")
    adjustment_note: str | None
    members: list[str] = Field(description="Статьи, которые покрывает лимит (справочник)")


class LimitsPreview(_Strict):
    """Сводка файла `LIMITS_INPUT` v2 (D117): введённые значения; факт не считается."""

    as_of_date: date | None
    articles_count: int
    gge_groups_count: int
    budget_total_rub: Money | None = Field(
        description="Сумма заданных бюджетов статей файла — не общий бюджет проекта"
    )
    articles: list[LimitArticlePreview]
    gge_groups: list[GgeGroupPreview]


class ImportSummary(_Strict):
    dimension: SummaryDimension = Field(description="Чем являются строки сводки")
    measure: SummaryMeasure | None = Field(description="Что суммируется; null — только число")
    periods: list[Period]
    total_amount_rub: Money | None
    lines: list[SummaryLine]
    as_of_dates: list[date]
    empty_values: int = Field(description="Численность: непредоставленные значения")
    limits: LimitsPreview | None = Field(
        default=None, description="Лимиты: статьи и лимиты ГГЭ файла; у других наборов null"
    )


class ReplacedVersion(_Strict):
    period: Period
    batch_id: int


class ImportDetails(ImportListItem):
    validated_at: datetime | None
    applied_by: str | None
    unit: str | None
    plan_version: PlanVersion | None
    can_apply: bool
    apply_block_reason: ApplyBlockReason | None
    can_rollback: bool
    rollback_block_reason: RollbackBlockReason | None
    can_activate: bool = Field(description="Версию можно сделать активной без повторной загрузки")
    activation_block_reason: ActivationBlockReason | None
    is_fully_active: bool = Field(description="Версия активна во всём своём scope")
    can_cancel: bool = Field(description="Непринятую загрузку можно отменить")
    cancel_block_reason: CancelBlockReason | None
    can_delete_file: bool = Field(description="Оригинал файла можно удалить из хранилища")
    file_delete_block_reason: FileDeleteBlockReason | None = None
    summary: ImportSummary | None = Field(description="null — сводки нет (ошибки, миграция)")
    active_periods: list[Period] = Field(description="Периоды, где загрузка активна сейчас")
    scope_periods: list[Period] = Field(
        description="Периоды, где версия когда-либо была активна: из них выбирают при активации"
    )
    replaced_versions: list[ReplacedVersion] = Field(
        description="Для VALIDATED: активные версии, которые заменит применение"
    )
    closed_periods: list[Period] = Field(
        description="Закрытые периоды, затронутые применением (VALIDATED) или откатом"
    )
    issues: list[ImportIssue]


class UploadForm(BaseModel):
    """Текстовые поля multipart-запроса загрузки; файл — отдельная часть `file`."""

    model_config = ConfigDict(extra="forbid")

    dataset_type: DatasetType
    plan_version_code: PlanVersionCode | None = None
    plan_version_name: PlanVersionName | None = None
    #: Год загрузки: только для наборов, где его задаёт пользователь (D145).
    year: Annotated[int, Field(ge=YEAR_MIN, le=YEAR_MAX)] | None = None


class RollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_REASON_LENGTH),
        Field(examples=["Загружен файл не того месяца"]),
    ]
