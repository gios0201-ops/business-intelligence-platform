"""Ошибки Admin workflow загрузок (этап 11), которых нет в прикладном слое импорта.

Доменные ошибки импорта (`BatchNotFoundError`, `BatchNotApplicableError`, `ClosedPeriodError`,
`NotLatestVersionError` и др.) отображаются в HTTP напрямую — здесь только то, что относится к
приёму файла через API и к политике отката из интерфейса.
"""

from collections.abc import Sequence

from app.services.imports.validation import ValidationIssue


class ImportFileTooLargeError(RuntimeError):
    """Файл или тело запроса больше допустимого размера."""


class ImportFileTypeUnsupportedError(RuntimeError):
    """Не `.xlsx`: расширение, тип содержимого, сигнатура или структура архива."""

    def __init__(self, issues: Sequence[ValidationIssue] = ()) -> None:
        super().__init__("формат файла не поддерживается")
        self.issues = tuple(issues)


class ImportFileRejectedError(RuntimeError):
    """Файл XLSX, но не шаблон, из которого можно создать загрузку: батч не создан."""

    def __init__(self, issues: Sequence[ValidationIssue]) -> None:
        super().__init__("файл отклонён")
        self.issues = tuple(issues)


class ImportRollbackNotAllowedError(RuntimeError):
    """Откат запрещён: загрузка не последняя или создана не из шаблона (D82)."""


class ImportFileUnavailableError(RuntimeError):
    """Оригинала файла загрузки в хранилище нет: его удалили или он там не появлялся (D149)."""
