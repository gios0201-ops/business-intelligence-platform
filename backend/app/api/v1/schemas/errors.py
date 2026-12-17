"""Единый контракт ошибок API (D52).

Ошибки валидации параметров остаются стандартным ответом FastAPI 422. Доменные и
непредвиденные ошибки возвращаются в этой форме: машинный код и нейтральный текст, без
SQL, путей, трассировок и параметров подключения.

Необязательные поля есть только у отдельных кодов и не выводятся, если не заданы:
`batch_id` — у `IMPORT_DUPLICATE` (существующая загрузка), `issues` — у отказов приёма
файла `IMPORT_FILE_TYPE_UNSUPPORTED` и `IMPORT_FILE_REJECTED` (этап 11).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

ErrorCode = Literal[
    "MAIL_UNAVAILABLE",
    "AUTH_REQUIRED",
    "FORBIDDEN",
    "CSRF_FAILED",
    "INVALID_OR_EXPIRED_CODE",
    "USER_NOT_FOUND",
    "USER_ALREADY_EXISTS",
    "EMAIL_DOMAIN_NOT_ALLOWED",
    "CANNOT_MODIFY_SELF_ACCESS",
    "CANNOT_DELETE_SELF",
    "DELETE_CONFIRMATION_MISMATCH",
    "LAST_ACTIVE_ADMIN_REQUIRED",
    "IMPORT_NOT_FOUND",
    "IMPORT_INVALID_STATE",
    "IMPORT_FILE_TOO_LARGE",
    "IMPORT_FILE_TYPE_UNSUPPORTED",
    "IMPORT_FILE_REJECTED",
    "IMPORT_DUPLICATE",
    "IMPORT_HAS_ERRORS",
    "IMPORT_APPLY_NOT_ALLOWED",
    "IMPORT_ROLLBACK_NOT_ALLOWED",
    "IMPORT_ACTIVATION_NOT_ALLOWED",
    "IMPORT_PERIODS_OUT_OF_SCOPE",
    "IMPORT_CANCEL_NOT_ALLOWED",
    "IMPORT_FILE_UNAVAILABLE",
    "PERIOD_CLOSED",
    "PERIOD_NOT_FOUND",
    "PERIOD_STATUS_CONFLICT",
    "OPENING_BALANCE_NOT_FOUND",
    "OPENING_BALANCE_NOT_ACTIVE",
    "PLAN_VERSION_NOT_FOUND",
    "PLAN_VERSION_NOT_READY",
    "YEAR_NOT_AVAILABLE",
    "DIMENSION_NOT_AVAILABLE",
    "LIMIT_ARTICLE_NOT_FOUND",
    "GGE_GROUP_NOT_FOUND",
    "DATA_STATE_INCONSISTENT",
    "INTERNAL_ERROR",
]


class ErrorIssue(BaseModel):
    """Замечание проверки файла, из-за которого загрузка не создана."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    sheet: str | None = None
    row: int | None = None
    column: str | None = None


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: ErrorCode
    message: str
    batch_id: int | None = None
    issues: list[ErrorIssue] | None = None


class ErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail
