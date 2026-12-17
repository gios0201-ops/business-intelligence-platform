"""Отображение ошибок в единый контракт API (D52).

| Исключение | HTTP | Код |
|---|---|---|
| `AuthRequiredError` | 401 | `AUTH_REQUIRED` |
| `InvalidOrExpiredCodeError` | 401 | `INVALID_OR_EXPIRED_CODE` |
| `ForbiddenError` | 403 | `FORBIDDEN` |
| `CsrfFailedError` | 403 | `CSRF_FAILED` |
| `EmailDomainNotAllowedError` | 400 | `EMAIL_DOMAIN_NOT_ALLOWED` |
| `UserNotFoundError` | 404 | `USER_NOT_FOUND` |
| `UserAlreadyExistsError` | 409 | `USER_ALREADY_EXISTS` |
| `CannotModifySelfAccessError` | 409 | `CANNOT_MODIFY_SELF_ACCESS` |
| `CannotDeleteSelfError` | 409 | `CANNOT_DELETE_SELF` |
| `DeleteConfirmationMismatchError` | 400 | `DELETE_CONFIRMATION_MISMATCH` |
| `ImportFileUnavailableError` | 409 | `IMPORT_FILE_UNAVAILABLE` |
| `LastActiveAdminRequiredError` | 409 | `LAST_ACTIVE_ADMIN_REQUIRED` |
| `BatchNotFoundError` | 404 | `IMPORT_NOT_FOUND` |
| `BatchNotApplicableError`, `StoredFileMismatchError` | 409 | `IMPORT_INVALID_STATE` |
| `RollbackError` (кроме `NotLatestVersionError`) | 409 | `IMPORT_INVALID_STATE` |
| `ImportFileTooLargeError` | 413 | `IMPORT_FILE_TOO_LARGE` |
| `ImportFileTypeUnsupportedError` | 415 | `IMPORT_FILE_TYPE_UNSUPPORTED` (+ `issues`) |
| `ImportFileRejectedError` | 400 | `IMPORT_FILE_REJECTED` (+ `issues`) |
| `DuplicateImportError` | 409 | `IMPORT_DUPLICATE` (+ `batch_id`) |
| `BatchHasErrorsError` | 409 | `IMPORT_HAS_ERRORS` |
| `ApplyNotAllowedError` | 409 | `IMPORT_APPLY_NOT_ALLOWED` |
| `NotLatestVersionError`, `ImportRollbackNotAllowedError` | 409 | `IMPORT_ROLLBACK_NOT_ALLOWED` |
| `ClosedPeriodError`, `activation.ClosedPeriodsError` | 409 | `PERIOD_CLOSED` |
| `PeriodsOutOfScopeError`, `ActualizationPeriodsError` | 409 | `IMPORT_PERIODS_OUT_OF_SCOPE` |
| `FileDeletionError`, `ImportFileUnavailableError` | 409 | `IMPORT_FILE_UNAVAILABLE` |
| `ActivationError` (прочие) | 409 | `IMPORT_ACTIVATION_NOT_ALLOWED` |
| `CancellationError` | 409 | `IMPORT_CANCEL_NOT_ALLOWED` |
| `PeriodNotFoundError` | 404 | `PERIOD_NOT_FOUND` |
| `PeriodTransitionError`, `PeriodWithoutDataError` | 409 | `PERIOD_STATUS_CONFLICT` |
| `OpeningBalanceNotFoundError` | 404 | `OPENING_BALANCE_NOT_FOUND` |
| `OpeningBalanceNotActiveError` | 409 | `OPENING_BALANCE_NOT_ACTIVE` |
| `PlanVersionNotFoundError` | 404 | `PLAN_VERSION_NOT_FOUND` |
| `PlanVersionNotReadyError` | 409 | `PLAN_VERSION_NOT_READY` |
| `YearNotAvailableError` | 404 | `YEAR_NOT_AVAILABLE` |
| `DimensionNotAvailableError` | 404 | `DIMENSION_NOT_AVAILABLE` |
| `LimitArticleNotFoundError` | 404 | `LIMIT_ARTICLE_NOT_FOUND` |
| `GgeGroupNotFoundError` | 404 | `GGE_GROUP_NOT_FOUND` |
| `DataStateInconsistentError` | 409 | `DATA_STATE_INCONSISTENT` |
| любое другое | 500 | `INTERNAL_ERROR` |

Бизнес-состояния (`NO_DATA`, `OPEN`, отсутствующий план, неподтверждённый остаток,
недоступные лимиты) исключений не порождают и отдаются как 200. Причина отказа в доступе
(нет cookie, сессия истекла или отозвана, пользователь неактивен) наружу не раскрывается.
"""

import logging
from collections.abc import Callable, Sequence
from typing import Any, Final

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.api.v1.csrf import CsrfFailedError
from app.api.v1.schemas.errors import ErrorCode, ErrorDetail, ErrorIssue, ErrorResponse
from app.services.auth.errors import (
    AuthRequiredError,
    ForbiddenError,
    InvalidOrExpiredCodeError,
    MailUnavailableError,
)
from app.services.calculations.errors import (
    DataStateInconsistentError,
    DimensionNotAvailableError,
    GgeGroupNotFoundError,
    LimitArticleNotFoundError,
    YearNotAvailableError,
)
from app.services.imports.admin.errors import (
    ImportFileRejectedError,
    ImportFileTooLargeError,
    ImportFileTypeUnsupportedError,
    ImportFileUnavailableError,
    ImportRollbackNotAllowedError,
)
from app.services.imports.admin.opening_balance import (
    OpeningBalanceNotActiveError,
    OpeningBalanceNotFoundError,
)
from app.services.imports.admin.periods import PeriodNotFoundError, PeriodWithoutDataError
from app.services.imports.application.activation import (
    ActivationError,
)
from app.services.imports.application.activation import (
    ClosedPeriodsError as ActivationClosedPeriodsError,
)
from app.services.imports.application.activation import (
    PeriodsOutOfScopeError as ActivationOutOfScopeError,
)
from app.services.imports.application.cancellation import CancellationError
from app.services.imports.application.file_removal import FileDeletionError
from app.services.imports.application.import_service import (
    ActualizationPeriodsError,
    ApplyNotAllowedError,
    BatchHasErrorsError,
    BatchNotApplicableError,
    BatchNotFoundError,
    DuplicateImportError,
    StoredFileMismatchError,
)
from app.services.imports.application.periods import ClosedPeriodError, PeriodTransitionError
from app.services.imports.application.rollback import NotLatestVersionError, RollbackError
from app.services.imports.validation import ValidationIssue
from app.services.plans.errors import PlanVersionNotFoundError, PlanVersionNotReadyError
from app.services.users.errors import (
    CannotDeleteSelfError,
    CannotModifySelfAccessError,
    DeleteConfirmationMismatchError,
    EmailDomainNotAllowedError,
    LastActiveAdminRequiredError,
    UserAlreadyExistsError,
    UserNotFoundError,
)

logger = logging.getLogger(__name__)

NO_STORE: Final = {"Cache-Control": "no-store"}

MESSAGES: Final[dict[ErrorCode, str]] = {
    "MAIL_UNAVAILABLE": "Mail service temporarily unavailable",
    "AUTH_REQUIRED": "Authentication required",
    "FORBIDDEN": "Access denied",
    "CSRF_FAILED": "Request origin validation failed",
    "USER_NOT_FOUND": "User not found",
    "USER_ALREADY_EXISTS": "User with this email already exists",
    "EMAIL_DOMAIN_NOT_ALLOWED": "Email domain is not allowed",
    "CANNOT_MODIFY_SELF_ACCESS": "Own access cannot be changed",
    "CANNOT_DELETE_SELF": "Own account cannot be deleted",
    "DELETE_CONFIRMATION_MISMATCH": "Deletion confirmation does not match",
    "LAST_ACTIVE_ADMIN_REQUIRED": "At least one active administrator is required",
    "IMPORT_NOT_FOUND": "Import not found",
    "IMPORT_INVALID_STATE": "Import state does not allow this operation",
    "IMPORT_FILE_TOO_LARGE": "Uploaded file is too large",
    "IMPORT_FILE_TYPE_UNSUPPORTED": "Only .xlsx files are supported",
    "IMPORT_FILE_REJECTED": "File is not a valid import template",
    "IMPORT_DUPLICATE": "This file has already been uploaded",
    "IMPORT_HAS_ERRORS": "Import has validation errors",
    "IMPORT_APPLY_NOT_ALLOWED": "Dataset cannot be applied until business confirmation",
    "IMPORT_ROLLBACK_NOT_ALLOWED": "Import cannot be rolled back",
    "IMPORT_ACTIVATION_NOT_ALLOWED": "Import version cannot be activated",
    "IMPORT_PERIODS_OUT_OF_SCOPE": "Selected periods are outside the version scope",
    "IMPORT_CANCEL_NOT_ALLOWED": "Import cannot be cancelled",
    "IMPORT_FILE_UNAVAILABLE": "Original import file is no longer stored",
    "PERIOD_CLOSED": "Period is closed",
    "PERIOD_NOT_FOUND": "Period not found",
    "PERIOD_STATUS_CONFLICT": "Period status does not allow this operation",
    "OPENING_BALANCE_NOT_FOUND": "Opening balance import not found",
    "OPENING_BALANCE_NOT_ACTIVE": "Opening balance import is not the active value",
    "PLAN_VERSION_NOT_FOUND": "Plan version not found",
    "PLAN_VERSION_NOT_READY": "Plan version has no applied plan data",
    "INVALID_OR_EXPIRED_CODE": "Invalid or expired verification code",
    "YEAR_NOT_AVAILABLE": "Requested year is not available",
    "DIMENSION_NOT_AVAILABLE": "Requested filter value is not available",
    "LIMIT_ARTICLE_NOT_FOUND": "Limit article not found",
    "GGE_GROUP_NOT_FOUND": "GGE group not found",
    "DATA_STATE_INCONSISTENT": "Dashboard data state is inconsistent",
    "INTERNAL_ERROR": "Internal server error",
}


# Отказ применения по источнику — не «ждёт подтверждения»: текст не должен вводить в заблуждение.
UNSUPPORTED_SOURCE_MESSAGE: Final = "Import from this source cannot be applied"
MAX_ERROR_ISSUES: Final = 50


def error_response(
    status_code: int,
    code: ErrorCode,
    *,
    message: str | None = None,
    batch_id: int | None = None,
    issues: Sequence[ValidationIssue] | None = None,
) -> JSONResponse:
    error_issues = (
        [
            ErrorIssue(
                code=issue.code,
                message=issue.message,
                sheet=issue.sheet,
                row=issue.row,
                column=issue.column,
            )
            for issue in issues[:MAX_ERROR_ISSUES]
        ]
        if issues is not None
        else None
    )
    detail_kwargs: dict[str, Any] = {"code": code, "message": message or MESSAGES[code]}
    if batch_id is not None:
        detail_kwargs["batch_id"] = batch_id
    if error_issues is not None:
        detail_kwargs["issues"] = error_issues
    body = ErrorResponse(error=ErrorDetail(**detail_kwargs))
    # exclude_unset: необязательные поля появляются только у кодов, которые их задают.
    return JSONResponse(
        status_code=status_code, content=body.model_dump(exclude_unset=True), headers=NO_STORE
    )


def _auth_required(request: Request, exc: Exception) -> JSONResponse:
    return error_response(status.HTTP_401_UNAUTHORIZED, "AUTH_REQUIRED")


def _invalid_or_expired_code(request: Request, exc: Exception) -> JSONResponse:
    return error_response(status.HTTP_401_UNAUTHORIZED, "INVALID_OR_EXPIRED_CODE")


def _forbidden(request: Request, exc: Exception) -> JSONResponse:
    return error_response(status.HTTP_403_FORBIDDEN, "FORBIDDEN")


def _handler(status_code: int, code: ErrorCode) -> Callable[[Request, Exception], JSONResponse]:
    def handle(request: Request, exc: Exception) -> JSONResponse:
        return error_response(status_code, code)

    return handle


def _year_not_available(request: Request, exc: Exception) -> JSONResponse:
    return error_response(status.HTTP_404_NOT_FOUND, "YEAR_NOT_AVAILABLE")


def _dimension_not_available(request: Request, exc: Exception) -> JSONResponse:
    return error_response(status.HTTP_404_NOT_FOUND, "DIMENSION_NOT_AVAILABLE")


def _data_state_inconsistent(request: Request, exc: Exception) -> JSONResponse:
    # Техническое описание нарушения — только в лог.
    logger.error(
        "Dashboard data state is inconsistent: %s %s",
        request.method,
        request.url.path,
        exc_info=exc,
    )
    return error_response(status.HTTP_409_CONFLICT, "DATA_STATE_INCONSISTENT")


def _duplicate_import(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, DuplicateImportError)
    return error_response(status.HTTP_409_CONFLICT, "IMPORT_DUPLICATE", batch_id=exc.batch_id)


def _file_type_unsupported(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ImportFileTypeUnsupportedError)
    return error_response(
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "IMPORT_FILE_TYPE_UNSUPPORTED", issues=exc.issues
    )


def _file_rejected(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ImportFileRejectedError)
    return error_response(status.HTTP_400_BAD_REQUEST, "IMPORT_FILE_REJECTED", issues=exc.issues)


def _apply_not_allowed(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApplyNotAllowedError)
    message = (
        UNSUPPORTED_SOURCE_MESSAGE
        if exc.reason == ApplyNotAllowedError.UNSUPPORTED_SOURCE
        else None
    )
    return error_response(status.HTTP_409_CONFLICT, "IMPORT_APPLY_NOT_ALLOWED", message=message)


def _stored_file_mismatch(request: Request, exc: Exception) -> JSONResponse:
    # Расхождение хранилища и БД — только в лог: путь и SHA256 наружу не отдаются.
    logger.error("Import file check failed: %s %s: %s", request.method, request.url.path, exc)
    return error_response(status.HTTP_409_CONFLICT, "IMPORT_INVALID_STATE")


def internal_error_response() -> JSONResponse:
    """Ответ на непредвиденную ошибку: без типа исключения, трассировки и SQL."""
    return error_response(status.HTTP_500_INTERNAL_SERVER_ERROR, "INTERNAL_ERROR")


def _internal_error(request: Request, exc: Exception) -> JSONResponse:
    # Необработанные исключения запросов перехватывает RequestContextMiddleware: он пишет
    # трассировку с request_id и отдаёт этот же ответ. Обработчик остаётся страховкой для
    # исключения за пределами middleware; трассировку тогда пишет uvicorn.
    return internal_error_response()


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(MailUnavailableError, _handler(503, "MAIL_UNAVAILABLE"))
    app.add_exception_handler(AuthRequiredError, _auth_required)
    app.add_exception_handler(InvalidOrExpiredCodeError, _invalid_or_expired_code)
    app.add_exception_handler(ForbiddenError, _forbidden)
    exception_mappings: list[tuple[type[Exception], int, ErrorCode]] = [
        (CsrfFailedError, status.HTTP_403_FORBIDDEN, "CSRF_FAILED"),
        (EmailDomainNotAllowedError, status.HTTP_400_BAD_REQUEST, "EMAIL_DOMAIN_NOT_ALLOWED"),
        (UserNotFoundError, status.HTTP_404_NOT_FOUND, "USER_NOT_FOUND"),
        (UserAlreadyExistsError, status.HTTP_409_CONFLICT, "USER_ALREADY_EXISTS"),
        (CannotModifySelfAccessError, status.HTTP_409_CONFLICT, "CANNOT_MODIFY_SELF_ACCESS"),
        (CannotDeleteSelfError, status.HTTP_409_CONFLICT, "CANNOT_DELETE_SELF"),
        (
            DeleteConfirmationMismatchError,
            status.HTTP_400_BAD_REQUEST,
            "DELETE_CONFIRMATION_MISMATCH",
        ),
        (LastActiveAdminRequiredError, status.HTTP_409_CONFLICT, "LAST_ACTIVE_ADMIN_REQUIRED"),
        (BatchNotFoundError, status.HTTP_404_NOT_FOUND, "IMPORT_NOT_FOUND"),
        (BatchNotApplicableError, status.HTTP_409_CONFLICT, "IMPORT_INVALID_STATE"),
        (RollbackError, status.HTTP_409_CONFLICT, "IMPORT_INVALID_STATE"),
        (ImportFileTooLargeError, status.HTTP_413_CONTENT_TOO_LARGE, "IMPORT_FILE_TOO_LARGE"),
        (BatchHasErrorsError, status.HTTP_409_CONFLICT, "IMPORT_HAS_ERRORS"),
        (NotLatestVersionError, status.HTTP_409_CONFLICT, "IMPORT_ROLLBACK_NOT_ALLOWED"),
        (ImportRollbackNotAllowedError, status.HTTP_409_CONFLICT, "IMPORT_ROLLBACK_NOT_ALLOWED"),
        (ActivationClosedPeriodsError, status.HTTP_409_CONFLICT, "PERIOD_CLOSED"),
        (ActivationOutOfScopeError, status.HTTP_409_CONFLICT, "IMPORT_PERIODS_OUT_OF_SCOPE"),
        (ActivationError, status.HTTP_409_CONFLICT, "IMPORT_ACTIVATION_NOT_ALLOWED"),
        (CancellationError, status.HTTP_409_CONFLICT, "IMPORT_CANCEL_NOT_ALLOWED"),
        (FileDeletionError, status.HTTP_409_CONFLICT, "IMPORT_FILE_UNAVAILABLE"),
        (ImportFileUnavailableError, status.HTTP_409_CONFLICT, "IMPORT_FILE_UNAVAILABLE"),
        (
            ActualizationPeriodsError,
            status.HTTP_409_CONFLICT,
            "IMPORT_PERIODS_OUT_OF_SCOPE",
        ),
        (ClosedPeriodError, status.HTTP_409_CONFLICT, "PERIOD_CLOSED"),
        (PeriodNotFoundError, status.HTTP_404_NOT_FOUND, "PERIOD_NOT_FOUND"),
        (PeriodTransitionError, status.HTTP_409_CONFLICT, "PERIOD_STATUS_CONFLICT"),
        (PeriodWithoutDataError, status.HTTP_409_CONFLICT, "PERIOD_STATUS_CONFLICT"),
        (OpeningBalanceNotFoundError, status.HTTP_404_NOT_FOUND, "OPENING_BALANCE_NOT_FOUND"),
        (OpeningBalanceNotActiveError, status.HTTP_409_CONFLICT, "OPENING_BALANCE_NOT_ACTIVE"),
        (PlanVersionNotFoundError, status.HTTP_404_NOT_FOUND, "PLAN_VERSION_NOT_FOUND"),
        (PlanVersionNotReadyError, status.HTTP_409_CONFLICT, "PLAN_VERSION_NOT_READY"),
        (LimitArticleNotFoundError, status.HTTP_404_NOT_FOUND, "LIMIT_ARTICLE_NOT_FOUND"),
        (GgeGroupNotFoundError, status.HTTP_404_NOT_FOUND, "GGE_GROUP_NOT_FOUND"),
    ]
    for exception, status_code, code in exception_mappings:
        app.add_exception_handler(exception, _handler(status_code, code))
    app.add_exception_handler(DuplicateImportError, _duplicate_import)
    app.add_exception_handler(ImportFileTypeUnsupportedError, _file_type_unsupported)
    app.add_exception_handler(ImportFileRejectedError, _file_rejected)
    app.add_exception_handler(ApplyNotAllowedError, _apply_not_allowed)
    app.add_exception_handler(StoredFileMismatchError, _stored_file_mismatch)
    app.add_exception_handler(YearNotAvailableError, _year_not_available)
    app.add_exception_handler(DimensionNotAvailableError, _dimension_not_available)
    app.add_exception_handler(DataStateInconsistentError, _data_state_inconsistent)
    app.add_exception_handler(Exception, _internal_error)
