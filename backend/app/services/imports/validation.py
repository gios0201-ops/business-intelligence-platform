"""Доменная модель результата валидации импорта.

Модель намеренно не зависит от FastAPI, HTTP и ORM: её используют парсер, будущий
API-слой и будущая запись в `import_error`. Уровни совпадают с `ERROR_SEVERITIES`
модели `import_error` (проверяется тестом).
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any, Final

SEVERITY_ERROR: Final = "ERROR"
SEVERITY_WARNING: Final = "WARNING"
SEVERITY_INFO: Final = "INFO"
SEVERITIES: Final = (SEVERITY_ERROR, SEVERITY_WARNING, SEVERITY_INFO)

# Исходное значение в отчёте обрезается: файл может содержать очень длинный текст.
MAX_RAW_VALUE_LENGTH: Final = 200


def format_raw_value(value: Any) -> str | None:
    """Готовит исходное значение ячейки к показу в отчёте."""
    if value is None:
        return None
    text = value if isinstance(value, str) else str(value)
    if len(text) > MAX_RAW_VALUE_LENGTH:
        return text[: MAX_RAW_VALUE_LENGTH - 1] + "…"
    return text


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """Одно замечание валидации, привязанное к месту в файле, если оно известно."""

    code: str
    message: str
    severity: str = SEVERITY_ERROR
    sheet: str | None = None
    row: int | None = None
    column: str | None = None
    raw_value: str | None = None

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError(f"неизвестный уровень: {self.severity}")

    @property
    def is_error(self) -> bool:
        return self.severity == SEVERITY_ERROR

    @property
    def location(self) -> str:
        """Человекочитаемое место замечания: «лист, строка N, колонка»."""
        parts = [part for part in (self.sheet, self.column) if part]
        if self.row is not None:
            parts.insert(1 if self.sheet else 0, f"строка {self.row}")
        return ", ".join(parts)


@dataclass(slots=True)
class ValidationResult:
    """Накопитель замечаний. Пустой список ошибок означает, что файл пригоден к применению."""

    issues: list[ValidationIssue] = field(default_factory=list)

    def add(
        self,
        code: str,
        message: str,
        *,
        severity: str = SEVERITY_ERROR,
        sheet: str | None = None,
        row: int | None = None,
        column: str | None = None,
        raw_value: Any = None,
    ) -> ValidationIssue:
        issue = ValidationIssue(
            code=code,
            message=message,
            severity=severity,
            sheet=sheet,
            row=row,
            column=column,
            raw_value=format_raw_value(raw_value),
        )
        self.issues.append(issue)
        return issue

    def extend(self, issues: Iterable[ValidationIssue]) -> None:
        self.issues.extend(issues)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity == SEVERITY_ERROR]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity == SEVERITY_WARNING]

    @property
    def has_errors(self) -> bool:
        return any(issue.severity == SEVERITY_ERROR for issue in self.issues)

    def codes(self) -> set[str]:
        return {issue.code for issue in self.issues}

    def __iter__(self) -> Iterator[ValidationIssue]:
        return iter(self.issues)

    def __len__(self) -> int:
        return len(self.issues)
