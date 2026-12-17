"""`/api/v1/admin/imports` — загрузка Excel, предпросмотр, история, применение и откат (этап 11).

Только ADMIN; изменяющие запросы — с защитой CSRF роутера `/api/v1` (D71). Маршрут проверяет
запрос и вызывает `AdminImportService`; правила workflow — в прикладном слое импорта.

Загрузка никогда не применяет данные: `POST /admin/imports` создаёт проверенную загрузку, а
активные версии меняет только отдельный `POST /admin/imports/{batch_id}/apply`.

Тело multipart разбирается вручную внутри обработчика, а не параметрами `File`/`Form`: так
CSRF, сессия и роль проверяются до чтения тела, а размер ограничивается во время приёма
потока (D79). Разбор и проверка файла выполняются в пуле потоков.
"""

import re
from collections.abc import AsyncGenerator, Sequence
from decimal import Decimal
from typing import Annotated, Any, Final, cast
from urllib.parse import quote

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import Engine
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.api.v1.admin_users import ACCESS_RESPONSES, require_admin
from app.api.v1.errors import NO_STORE
from app.api.v1.schemas.admin_imports import (
    ActivationPreview,
    ActivationPreviewPeriod,
    ActivationRequest,
    ActivationResult,
    ApplyRequest,
    BatchStatus,
    CancellationResult,
    DatasetType,
    FileDeletionResult,
    GgeGroupPreview,
    ImportCatalog,
    ImportCounts,
    ImportDataset,
    ImportDetails,
    ImportHistoryItem,
    ImportIssue,
    ImportList,
    ImportSummary,
    LimitArticlePreview,
    LimitsPreview,
    MappingStatus,
    PlanVersion,
    ReplacedVersion,
    RestoredVersion,
    RollbackPreview,
    RollbackPreviewPeriod,
    RollbackRequest,
    SummaryLine,
    UploadForm,
)
from app.api.v1.schemas.dashboard import PERIOD_PATTERN
from app.api.v1.schemas.errors import ErrorResponse
from app.api.v1.security import SettingsDep
from app.core.database import get_engine
from app.models.imports import DATASET_TYPES
from app.services.auth.service import AuthPrincipal
from app.services.calculations.serialization import money as _money
from app.services.calculations.serialization import period as _period_or_none
from app.services.imports import errors as import_errors
from app.services.imports.admin import service as admin
from app.services.imports.admin.errors import (
    ImportFileTooLargeError,
    ImportFileTypeUnsupportedError,
)
from app.services.imports.application.import_service import PlanVersionRequest
from app.services.imports.application.summary import ImportSummary as SummaryModel
from app.services.imports.application.summary import LimitsPreview as LimitsModel
from app.services.imports.validation import ValidationIssue

DEFAULT_PAGE_SIZE: Final = 50
# Запас на границы и заголовки частей multipart сверх размера самого файла.
MULTIPART_OVERHEAD_BYTES: Final = 64 * 1024
MAX_TEXT_PART_BYTES: Final = 1024
MAX_TEXT_FIELDS: Final = 3
MAX_FILE_NAME_LENGTH: Final = 255
XLSX_MEDIA_TYPE: Final = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Браузеры без Excel присылают для .xlsx общий тип или не присылают его вовсе.
ACCEPTED_FILE_MEDIA_TYPES: Final = frozenset({XLSX_MEDIA_TYPE, "application/octet-stream", ""})
_CONTROL_CHARACTERS: Final = re.compile(r"[\x00-\x1f\x7f]")

AdminPrincipal = Annotated[AuthPrincipal, Depends(require_admin)]

router = APIRouter(prefix="/admin/imports", tags=["admin"])


def get_admin_import_service(
    engine: Annotated[Engine, Depends(get_engine)], settings: SettingsDep
) -> admin.AdminImportService:
    return admin.AdminImportService.from_settings(engine, settings)


AdminImportServiceDep = Annotated[admin.AdminImportService, Depends(get_admin_import_service)]

BatchId = Annotated[int, Path(ge=1)]

STATE_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    **ACCESS_RESPONSES,
    404: {"model": ErrorResponse, "description": "Загрузка не найдена"},
    409: {"model": ErrorResponse, "description": "Состояние загрузки не допускает операцию"},
}

UPLOAD_OPENAPI: Final[dict[str, Any]] = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["dataset_type", "file"],
                    "properties": {
                        "dataset_type": {"type": "string", "enum": list(DATASET_TYPES)},
                        "file": {
                            "type": "string",
                            "format": "binary",
                            "description": "Файл шаблона .xlsx",
                        },
                        "plan_version_code": {
                            "type": "string",
                            "description": "Обязательно для FIN_PLAN",
                            "pattern": r"^[A-Z][A-Z0-9_]*$",
                            "maxLength": 64,
                        },
                        "plan_version_name": {
                            "type": "string",
                            "description": "Обязательно для FIN_PLAN",
                            "maxLength": 200,
                        },
                        "year": {
                            "type": "integer",
                            "description": "Год загрузки; обязателен для LIMITS_INPUT (D145)",
                            "minimum": 2000,
                            "maximum": 2100,
                        },
                    },
                }
            }
        },
    }
}


def _period(period_id: int) -> str:
    value = _period_or_none(period_id)
    assert value is not None
    return value


def _period_ids(periods: Sequence[str] | None) -> list[int] | None:
    """`гггг-мм` → внутренний `ггггмм`; `None` остаётся «весь scope версии» (D140).

    Формат проверяется здесь же: в запрос приходит строка, а доменный слой работает только с
    номерами периодов. Неверный формат — 422, как у остальных параметров запроса.
    """
    if periods is None:
        return None
    parsed: list[int] = []
    for value in periods:
        if not re.fullmatch(PERIOD_PATTERN, value):
            raise RequestValidationError(
                [
                    {
                        "type": "value_error",
                        "loc": ("query", "periods"),
                        "msg": "Период задаётся как гггг-мм",
                        "input": value,
                    }
                ]
            )
        year, month = value.split("-")
        parsed.append(int(year) * 100 + int(month))
    return sorted(set(parsed))


def _counts(item: admin.ImportItem) -> ImportCounts:
    return ImportCounts(
        source_rows=item.rows_total,
        accepted_rows=item.rows_valid,
        rejected_rows=item.rows_rejected,
        skipped_rows=item.rows_ignored_empty,
        errors=item.errors,
        warnings=item.warnings,
    )


def _list_fields(item: admin.ImportItem) -> dict[str, Any]:
    return {
        "batch_id": item.batch_id,
        "dataset_type": item.dataset_type,
        "status": item.status,
        "source_system": item.source_system,
        "original_filename": item.original_filename,
        "created_at": item.created_at,
        "created_by": item.created_by,
        "applied_at": item.applied_at,
        "year": item.year,
        "version_no": item.version_no,
        "period_from": _period(item.period_from),
        "period_to": _period(item.period_to),
        "counts": _counts(item),
        "file_deleted": item.file_deleted,
    }


def _required_money(value: Decimal) -> str:
    """Обязательная сумма: то же представление, что у `money`, но без `null`."""
    text = _money(value)
    if text is None:  # pragma: no cover - `money` возвращает None только для None
        raise ValueError("обязательная сумма отсутствует")
    return text


def _limits(limits: LimitsModel | None) -> LimitsPreview | None:
    if limits is None:
        return None
    return LimitsPreview(
        as_of_date=limits.as_of_date,
        articles_count=len(limits.articles),
        gge_groups_count=len(limits.gge_groups),
        budget_total_rub=_money(limits.budget_total_rub),
        articles=[
            LimitArticlePreview(
                code=line.code,
                name=line.name,
                section=line.section,
                gge_group=line.gge_group,
                budget_rub=_money(line.budget_rub),
                historical_actual_rub=_money(line.historical_actual_rub),
                historical_actual_as_of=line.historical_actual_as_of,
                note=line.note,
                mapping_status=cast(MappingStatus, line.mapping_status),
                categories=list(line.categories),
            )
            for line in limits.articles
        ],
        gge_groups=[
            GgeGroupPreview(
                code=line.code,
                name=line.name,
                limit_rub=_required_money(line.limit_rub),
                adjustment_rub=_money(line.adjustment_rub),
                adjustment_note=line.adjustment_note,
                members=list(line.members),
            )
            for line in limits.gge_groups
        ],
    )


def _summary(summary: SummaryModel | None) -> ImportSummary | None:
    if summary is None:
        return None
    return ImportSummary(
        dimension=summary.dimension,
        measure=summary.measure,
        periods=[_period(period) for period in summary.periods],
        total_amount_rub=_money(summary.total_amount_rub),
        lines=[
            SummaryLine(label=line.label, amount_rub=_money(line.amount_rub), values=line.values)
            for line in summary.lines
        ],
        as_of_dates=list(summary.as_of_dates),
        empty_values=summary.empty_values,
        limits=_limits(summary.limits),
    )


def _details(details: admin.ImportDetails) -> ImportDetails:
    plan = details.plan_version
    return ImportDetails(
        **_list_fields(details.item),
        validated_at=details.validated_at,
        applied_by=details.applied_by,
        unit=details.unit,
        plan_version=(
            None
            if plan is None
            else PlanVersion(code=plan.code, name=plan.name, year=plan.year, status=plan.status)
        ),
        can_apply=details.can_apply,
        apply_block_reason=details.apply_block_reason,
        can_rollback=details.can_rollback,
        rollback_block_reason=details.rollback_block_reason,
        can_activate=details.can_activate,
        activation_block_reason=details.activation_block_reason,
        is_fully_active=details.is_fully_active,
        can_cancel=details.can_cancel,
        cancel_block_reason=details.cancel_block_reason,
        can_delete_file=details.can_delete_file,
        file_delete_block_reason=details.file_delete_block_reason,
        summary=_summary(details.summary),
        active_periods=[_period(period) for period in details.active_periods],
        scope_periods=[_period(period) for period in details.scope_periods],
        replaced_versions=[
            ReplacedVersion(period=_period(version.period_id), batch_id=version.batch_id)
            for version in details.replaced_versions
        ],
        closed_periods=[_period(period) for period in details.closed_periods],
        issues=[
            ImportIssue(
                severity=issue.severity,
                code=issue.code,
                message=issue.message,
                sheet=issue.sheet,
                row=issue.row,
                column=issue.column,
                value=issue.value,
            )
            for issue in details.issues
        ],
    )


# --- справочная информация ----------------------------------------------------------------


@router.get(
    "/datasets",
    response_model=ImportCatalog,
    summary="Наборы данных и версии планов для загрузки",
    responses=ACCESS_RESPONSES,
)
def get_catalog(
    response: Response, _: AdminPrincipal, service: AdminImportServiceDep
) -> ImportCatalog:
    catalog = service.catalog()
    response.headers.update(NO_STORE)
    return ImportCatalog(
        datasets=[
            ImportDataset(
                dataset_type=dataset.dataset_type,
                title=dataset.title,
                requires_plan_version=dataset.requires_plan_version,
                requires_year=dataset.requires_year,
                supports_partial_periods=dataset.supports_partial_periods,
                can_apply=dataset.can_apply,
            )
            for dataset in catalog.datasets
        ],
        plan_versions=[
            PlanVersion(code=plan.code, name=plan.name, year=plan.year, status=plan.status)
            for plan in catalog.plan_versions
        ],
        max_file_size_bytes=catalog.max_file_size_bytes,
        years=list(catalog.years),
    )


@router.get(
    "/templates/{dataset_type}",
    summary="Скачать шаблон Excel",
    description="Шаблон с актуальными справочниками. Имя файла фиксировано.",
    response_class=Response,
    responses={
        **ACCESS_RESPONSES,
        200: {"content": {XLSX_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}}},
    },
)
def download_template(
    dataset_type: DatasetType, _: AdminPrincipal, service: AdminImportServiceDep
) -> Response:
    file_name, content = service.template(dataset_type)
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "X-Content-Type-Options": "nosniff",
            **NO_STORE,
        },
    )


# --- история и детали ----------------------------------------------------------------------


@router.get(
    "/{batch_id}/file",
    summary="Скачать исходный Excel загрузки",
    description="Сохранённый оригинал, включая уже применённые версии. Данные не изменяются.",
    response_class=Response,
    responses={
        **STATE_RESPONSES,
        200: {"content": {XLSX_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}}},
    },
)
def download_import_file(
    batch_id: BatchId, _: AdminPrincipal, service: AdminImportServiceDep
) -> Response:
    file_name, content = service.download_original(batch_id)
    safe_name = _safe_file_name(file_name) or f"import-{batch_id}.xlsx"
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": (
                f'attachment; filename="import-{batch_id}.xlsx"; '
                f"filename*=UTF-8''{quote(safe_name, safe='')}"
            ),
            "X-Content-Type-Options": "nosniff",
            **NO_STORE,
        },
    )


@router.get("", response_model=ImportList, summary="История загрузок", responses=ACCESS_RESPONSES)
def list_imports(
    response: Response,
    _: AdminPrincipal,
    service: AdminImportServiceDep,
    limit: Annotated[int, Query(ge=1, le=admin.MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
    dataset_type: DatasetType | None = None,
    status_: Annotated[BatchStatus | None, Query(alias="status")] = None,
    year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
) -> ImportList:
    page = service.list_imports(
        limit=limit, offset=offset, dataset_type=dataset_type, status=status_, year=year
    )
    response.headers.update(NO_STORE)
    return ImportList(
        items=[
            ImportHistoryItem(
                **_list_fields(item),
                can_rollback=page.rollback_block_reasons.get(item.batch_id) is None,
                rollback_block_reason=page.rollback_block_reasons.get(item.batch_id),
                active_periods=[
                    _period(period) for period in page.active_periods.get(item.batch_id, ())
                ],
                scope_periods=[
                    _period(period) for period in page.scope_periods.get(item.batch_id, ())
                ],
                is_fully_active=page.fully_active.get(item.batch_id, False),
                can_activate=page.activation_block_reasons.get(item.batch_id) is None,
                activation_block_reason=page.activation_block_reasons.get(item.batch_id),
                can_cancel=page.cancel_block_reasons.get(item.batch_id) is None,
                cancel_block_reason=page.cancel_block_reasons.get(item.batch_id),
            )
            for item in page.items
        ],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{batch_id}",
    response_model=ImportDetails,
    summary="Загрузка: сводка, замечания, возможность применения и отката",
    responses=STATE_RESPONSES,
)
def get_import(
    batch_id: BatchId, response: Response, _: AdminPrincipal, service: AdminImportServiceDep
) -> ImportDetails:
    details = service.get_import(batch_id)
    response.headers.update(NO_STORE)
    return _details(details)


@router.get(
    "/{batch_id}/rollback-preview",
    response_model=RollbackPreview,
    summary="Что сделает откат: какая версия станет активной в каждом периоде",
    description=(
        "Только чтение. Восстанавливаемая версия определяется той же функцией, что и при "
        "откате, по текущему состоянию версий. Если откат запрещён — причина и пустой список."
    ),
    responses=STATE_RESPONSES,
)
def preview_rollback(
    batch_id: BatchId, response: Response, _: AdminPrincipal, service: AdminImportServiceDep
) -> RollbackPreview:
    preview = service.rollback_preview(batch_id)
    response.headers.update(NO_STORE)
    return RollbackPreview(
        batch_id=preview.batch_id,
        can_rollback=preview.can_rollback,
        rollback_block_reason=preview.rollback_block_reason,
        periods=[
            RollbackPreviewPeriod(
                period=_period(item.period_id),
                restores=(
                    None
                    if item.restores is None
                    else RestoredVersion(
                        batch_id=item.restores.batch_id,
                        version_no=item.restores.version_no,
                        original_filename=item.restores.original_filename,
                        applied_at=item.restores.applied_at,
                        status=item.restores.status,
                    )
                ),
            )
            for item in preview.periods
        ],
    )


# --- загрузка ------------------------------------------------------------------------------


def _validation_error(errors: list[dict[str, Any]]) -> RequestValidationError:
    return RequestValidationError(errors)


def _missing(field: str) -> dict[str, Any]:
    return {"type": "missing", "loc": ("body", field), "msg": "Field required", "input": None}


def _safe_file_name(raw: str | None) -> str:
    """Имя файла пользователя — только метаданные: без пути и управляющих символов."""
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = _CONTROL_CHARACTERS.sub("", name).strip()
    if len(name) > MAX_FILE_NAME_LENGTH:
        name = name[: MAX_FILE_NAME_LENGTH - len(".xlsx")] + ".xlsx"
    return name


async def _limited_stream(request: Request, max_bytes: int) -> AsyncGenerator[bytes, None]:
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > max_bytes:
            raise ImportFileTooLargeError()
        yield chunk


async def _read_form(request: Request, max_body_bytes: int) -> FormData:
    content_type = request.headers.get("content-type", "")
    if not content_type.lower().startswith("multipart/form-data"):
        raise _validation_error(
            [
                {
                    "type": "value_error",
                    "loc": ("body",),
                    "msg": "Expected multipart/form-data",
                    "input": None,
                }
            ]
        )
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > max_body_bytes:
        # Отказ до чтения тела.
        raise ImportFileTooLargeError()
    parser = MultiPartParser(
        request.headers,
        _limited_stream(request, max_body_bytes),
        max_files=1,
        max_fields=MAX_TEXT_FIELDS,
        max_part_size=MAX_TEXT_PART_BYTES,
    )
    try:
        return await parser.parse()
    except MultiPartException as exc:
        raise _validation_error(
            [{"type": "value_error", "loc": ("body",), "msg": exc.message, "input": None}]
        ) from exc


def _upload_fields(form: FormData) -> tuple[UploadForm, UploadFile]:
    values: dict[str, str] = {}
    files: list[UploadFile] = []
    for key, value in form.multi_items():
        if isinstance(value, UploadFile):
            if key != "file":
                raise _validation_error(
                    [
                        {
                            "type": "extra_forbidden",
                            "loc": ("body", key),
                            "msg": "Extra file part",
                            "input": None,
                        }
                    ]
                )
            files.append(value)
        elif key in values:
            raise _validation_error(
                [
                    {
                        "type": "value_error",
                        "loc": ("body", key),
                        "msg": "Duplicate field",
                        "input": None,
                    }
                ]
            )
        else:
            values[key] = value
    try:
        fields = UploadForm.model_validate(values)
    except ValidationError as exc:
        raise _validation_error(
            [
                {**error, "loc": ("body", *error["loc"])}
                for error in exc.errors(include_url=False, include_context=False)
            ]
        ) from exc
    if not files:
        raise _validation_error([_missing("file")])
    if fields.dataset_type in admin.PLAN_VERSION_DATASETS:
        missing = [
            _missing(name)
            for name in ("plan_version_code", "plan_version_name")
            if getattr(fields, name) is None
        ]
        if missing:
            raise _validation_error(missing)
    elif fields.plan_version_code is not None or fields.plan_version_name is not None:
        raise _validation_error(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "plan_version_code"),
                    "msg": "Plan version is only accepted for FIN_PLAN",
                    "input": None,
                }
            ]
        )
    # Год загрузки принимается только там, где его задаёт пользователь (D145): для остальных
    # наборов период определяется данными файла, и второй источник истины не нужен.
    if fields.year is not None and fields.dataset_type not in admin.EXPLICIT_YEAR_DATASETS:
        raise _validation_error(
            [
                {
                    "type": "value_error",
                    "loc": ("body", "year"),
                    "msg": "Year is only accepted for LIMITS_INPUT",
                    "input": fields.year,
                }
            ]
        )
    return fields, files[0]


def _unsupported(message: str) -> ImportFileTypeUnsupportedError:
    return ImportFileTypeUnsupportedError(
        [ValidationIssue(code=import_errors.FILE_NOT_XLSX, message=message)]
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ImportDetails,
    summary="Загрузить и проверить файл (без применения)",
    description=(
        "Файл разбирается и проверяется, сохраняется и получает статус `VALIDATED` или "
        "`VALIDATION_FAILED`. Активные версии данных не меняются: применение — отдельный запрос."
    ),
    openapi_extra=UPLOAD_OPENAPI,
    responses={
        **ACCESS_RESPONSES,
        400: {"model": ErrorResponse, "description": "Файл не является шаблоном загрузки"},
        409: {"model": ErrorResponse, "description": "Такой файл уже загружен (`batch_id`)"},
        413: {"model": ErrorResponse, "description": "Файл слишком большой"},
        415: {"model": ErrorResponse, "description": "Поддерживается только .xlsx"},
    },
)
async def upload_import(
    request: Request,
    response: Response,
    actor: AdminPrincipal,
    service: AdminImportServiceDep,
    settings: SettingsDep,
) -> ImportDetails:
    max_file_bytes = settings.import_max_file_size_bytes
    form = await _read_form(request, max_file_bytes + MULTIPART_OVERHEAD_BYTES)
    try:
        fields, upload = _upload_fields(form)
        file_name = _safe_file_name(upload.filename)
        if not file_name.lower().endswith(".xlsx"):
            raise _unsupported("ожидается файл .xlsx; форматы .xls и .csv не поддерживаются")
        media_type = (upload.content_type or "").split(";", 1)[0].strip().lower()
        if media_type not in ACCEPTED_FILE_MEDIA_TYPES:
            raise _unsupported("тип содержимого файла не соответствует .xlsx")
        if upload.size is not None and upload.size > max_file_bytes:
            raise ImportFileTooLargeError()
        payload = await upload.read()
    finally:
        await form.close()

    plan_version = (
        PlanVersionRequest(code=fields.plan_version_code, name=fields.plan_version_name)
        if fields.plan_version_code is not None and fields.plan_version_name is not None
        else None
    )
    details = await run_in_threadpool(
        service.upload,
        actor,
        payload=payload,
        file_name=file_name,
        dataset_type=fields.dataset_type,
        plan_version=plan_version,
        limits_year=fields.year,
    )
    response.headers.update(NO_STORE)
    return _details(details)


# --- применение и откат ----------------------------------------------------------------------


@router.post(
    "/{batch_id}/apply",
    response_model=ImportDetails,
    summary="Применить проверенную загрузку",
    description=(
        "Файл перечитывается и проверяется заново; строки, активные версии, статусы периодов, "
        "дата актуализации и аудит фиксируются одной транзакцией. Тело "
        '`{"periods": [...]}` актуализирует только выбранные месяцы файла: остальные остаются '
        "на своих версиях (D150). Дата актуализации этих месяцев ставится автоматически по "
        "серверному времени успешного применения (D156) — вводить её не нужно. Закрытый "
        "месяц среди выбранных отклоняет операцию целиком."
    ),
    responses=STATE_RESPONSES,
)
def apply_import(
    batch_id: BatchId,
    response: Response,
    actor: AdminPrincipal,
    service: AdminImportServiceDep,
    body: ApplyRequest | None = None,
) -> ImportDetails:
    details = service.apply(
        actor,
        batch_id,
        selected_periods=_period_ids(None if body is None else body.periods),
    )
    response.headers.update(NO_STORE)
    return _details(details)


@router.post(
    "/{batch_id}/rollback",
    response_model=ImportDetails,
    summary="Откатить последнюю применённую загрузку",
    responses=STATE_RESPONSES,
)
def rollback_import(
    batch_id: BatchId,
    body: RollbackRequest,
    response: Response,
    actor: AdminPrincipal,
    service: AdminImportServiceDep,
) -> ImportDetails:
    details = service.rollback(actor, batch_id, reason=body.reason)
    response.headers.update(NO_STORE)
    return _details(details)


@router.get(
    "/{batch_id}/activation-preview",
    response_model=ActivationPreview,
    summary="Что сделает активация версии: где она станет активной и что вытеснит",
    description=(
        "Только чтение. Версия активируется во всём своём scope — в периодах, где она когда-либо "
        "была активной. Если хотя бы один такой период закрыт, активация запрещена целиком: "
        "период переоткрывается отдельной операцией."
    ),
    responses=STATE_RESPONSES,
)
def preview_activation(
    batch_id: BatchId,
    response: Response,
    _: AdminPrincipal,
    service: AdminImportServiceDep,
    periods: Annotated[
        list[str] | None,
        Query(
            max_length=12,
            description="Выбранные месяцы `гггг-мм`; без параметра — весь scope версии",
        ),
    ] = None,
) -> ActivationPreview:
    preview = service.activation_preview(batch_id, periods=_period_ids(periods))
    response.headers.update(NO_STORE)
    return ActivationPreview(
        batch_id=preview.batch_id,
        dataset_type=preview.dataset_type,
        version_no=preview.version_no,
        original_filename=preview.original_filename,
        can_activate=preview.can_activate,
        activation_block_reason=preview.activation_block_reason,
        is_fully_active=preview.is_fully_active,
        supports_partial=preview.supports_partial,
        scope_periods=[_period(period) for period in preview.scope_periods],
        selected_periods=[_period(period) for period in preview.selected_periods],
        switching_periods=[_period(period) for period in preview.switching_periods],
        no_op_periods=[_period(period) for period in preview.no_op_periods],
        out_of_scope=[_period(period) for period in preview.out_of_scope],
        periods=[
            ActivationPreviewPeriod(
                period=_period(item.period_id),
                current=(
                    None
                    if item.current is None
                    else RestoredVersion(
                        batch_id=item.current.batch_id,
                        version_no=item.current.version_no,
                        original_filename=item.current.original_filename,
                        applied_at=item.current.applied_at,
                        status=item.current.status,
                    )
                ),
                already_active=item.already_active,
                closed=item.closed,
                selected=item.selected,
            )
            for item in preview.periods
        ],
        closed_periods=[_period(period) for period in preview.closed_periods],
    )


@router.post(
    "/{batch_id}/activate",
    response_model=ActivationResult,
    summary="Сделать сохранённую версию активной",
    description=(
        "Повторная загрузка файла не нужна: строки всех версий остаются в базе, переключаются "
        "только указатели активных версий (причина `RESTORE`). Откаченная версия возвращается в "
        "`APPLIED`, вытесненные — в `SUPERSEDED`. Если версия уже активна во всём scope, ответ "
        "`changed = false` без записей в журнале и аудите."
    ),
    responses=STATE_RESPONSES,
)
def activate_import(
    batch_id: BatchId,
    response: Response,
    actor: AdminPrincipal,
    service: AdminImportServiceDep,
    body: ActivationRequest | None = None,
) -> ActivationResult:
    result, details = service.activate(
        actor, batch_id, periods=_period_ids(None if body is None else body.periods)
    )
    response.headers.update(NO_STORE)
    return ActivationResult(
        changed=result.changed,
        selected_periods=[_period(period) for period in result.selected],
        periods=[_period(period) for period in result.periods],
        no_op_periods=[_period(period) for period in result.no_op],
        opened_periods=[_period(period) for period in result.opened_periods],
        details=_details(details),
    )


@router.post(
    "/{batch_id}/cancel",
    response_model=CancellationResult,
    summary="Отменить непринятую загрузку",
    description=(
        "Допустима только для загрузок без применённых строк (`UPLOADED`, `VALIDATED`, "
        "`VALIDATION_FAILED`): статус становится `CANCELLED`, файл убирается из хранилища, а "
        "запись загрузки и аудит остаются. Повторная отмена — `changed = false`."
    ),
    responses=STATE_RESPONSES,
)
def cancel_import(
    batch_id: BatchId, response: Response, actor: AdminPrincipal, service: AdminImportServiceDep
) -> CancellationResult:
    changed, file_removed, details = service.cancel(actor, batch_id)
    response.headers.update(NO_STORE)
    return CancellationResult(changed=changed, file_removed=file_removed, details=_details(details))


@router.delete(
    "/{batch_id}/file",
    response_model=FileDeletionResult,
    summary="Удалить оригинал файла загрузки",
    description=(
        "Удаляет из хранилища только исходный Excel (D149). Импортированные строки, активные "
        "версии, история версий и аудит остаются: загрузка продолжает работать, а применить "
        "её заново уже нельзя — подтверждать содержимое нечем. Повторное удаление — "
        "`changed = false`."
    ),
    responses=STATE_RESPONSES,
)
def delete_import_file(
    batch_id: BatchId, response: Response, actor: AdminPrincipal, service: AdminImportServiceDep
) -> FileDeletionResult:
    changed, details = service.delete_file(actor, batch_id)
    response.headers.update(NO_STORE)
    return FileDeletionResult(changed=changed, details=_details(details))
