"""Сохранение замечаний валидации в `import_error`.

Исходные значения обрезаются: файл пользователя может содержать очень длинный текст, а
таблица ошибок не предназначена для хранения содержимого книги. Количество сохраняемых
записей ограничено, чтобы одна неудачная загрузка не породила десятки тысяч строк.
"""

from collections.abc import Iterable
from typing import Final

from sqlalchemy import Connection, text

from app.services.imports.validation import SEVERITY_INFO, ValidationIssue

MAX_RAW_VALUE_LENGTH: Final = 1000
MAX_STORED_ISSUES: Final = 1000
TRUNCATION_MARKER: Final = "…[обрезано]"

_INSERT_SQL = text(
    "INSERT INTO import_error "
    "(batch_id, severity, sheet, row_no, column_name, error_code, message, raw_value) "
    "VALUES (:batch_id, :severity, :sheet, :row_no, :column_name, :error_code, "
    ":message, :raw_value)"
)


def _truncate(value: str | None) -> str | None:
    if value is None or len(value) <= MAX_RAW_VALUE_LENGTH:
        return value
    keep = MAX_RAW_VALUE_LENGTH - len(TRUNCATION_MARKER)
    return value[:keep] + TRUNCATION_MARKER


def save_issues(connection: Connection, batch_id: int, issues: Iterable[ValidationIssue]) -> int:
    """Записывает замечания загрузки; возвращает число сохранённых строк."""
    issues = list(issues)
    stored = issues[:MAX_STORED_ISSUES]
    if stored:
        connection.execute(
            _INSERT_SQL,
            [
                {
                    "batch_id": batch_id,
                    "severity": issue.severity,
                    "sheet": issue.sheet,
                    "row_no": issue.row,
                    "column_name": issue.column,
                    "error_code": issue.code,
                    "message": issue.message,
                    "raw_value": _truncate(issue.raw_value),
                }
                for issue in stored
            ],
        )

    skipped = len(issues) - len(stored)
    if skipped > 0:
        connection.execute(
            _INSERT_SQL,
            {
                "batch_id": batch_id,
                "severity": SEVERITY_INFO,
                "sheet": None,
                "row_no": None,
                "column_name": None,
                "error_code": "REPORT_TRUNCATED",
                "message": (
                    f"Показаны первые {MAX_STORED_ISSUES} замечаний; ещё {skipped} не сохранены."
                ),
                "raw_value": None,
            },
        )
    return len(stored) + (1 if skipped > 0 else 0)
