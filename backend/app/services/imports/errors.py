"""Стабильные машинные коды ошибок валидации импорта.

Коды не переводятся и не меняются: на них опираются отчёт об ошибках, будущая таблица
`import_error` (`error_code varchar(64)`) и клиент. Человекочитаемые тексты — русские и
формируются отдельно; сравнивать и фильтровать нужно по коду, а не по сообщению.

Имя каждой константы совпадает с её значением — из этого строится `ALL_ERROR_CODES`.
"""

from typing import Final

# --- Файл и служебные метаданные ---
FILE_NOT_XLSX: Final = "FILE_NOT_XLSX"
FILE_UNREADABLE: Final = "FILE_UNREADABLE"
MACRO_NOT_ALLOWED: Final = "MACRO_NOT_ALLOWED"
FILE_TOO_LARGE: Final = "FILE_TOO_LARGE"
XLSX_TOO_LARGE_UNCOMPRESSED: Final = "XLSX_TOO_LARGE_UNCOMPRESSED"
UNSAFE_ARCHIVE_ENTRY: Final = "UNSAFE_ARCHIVE_ENTRY"
ENCRYPTED_XLSX: Final = "ENCRYPTED_XLSX"
TOO_MANY_ROWS: Final = "TOO_MANY_ROWS"
MISSING_META: Final = "MISSING_META"
INVALID_META: Final = "INVALID_META"
UNKNOWN_DATASET_TYPE: Final = "UNKNOWN_DATASET_TYPE"
DATASET_TYPE_MISMATCH: Final = "DATASET_TYPE_MISMATCH"
INVALID_TEMPLATE_VERSION: Final = "INVALID_TEMPLATE_VERSION"
INVALID_UNIT: Final = "INVALID_UNIT"

# --- Структура листа ---
MISSING_SHEET: Final = "MISSING_SHEET"
MISSING_COLUMN: Final = "MISSING_COLUMN"
UNKNOWN_COLUMN: Final = "UNKNOWN_COLUMN"
DUPLICATE_COLUMN: Final = "DUPLICATE_COLUMN"
EMPTY_DATA: Final = "EMPTY_DATA"

# --- Содержимое ячеек ---
FORMULA_NOT_ALLOWED: Final = "FORMULA_NOT_ALLOWED"
EXCEL_ERROR_VALUE: Final = "EXCEL_ERROR_VALUE"
PARTIAL_ROW: Final = "PARTIAL_ROW"
INVALID_DATE: Final = "INVALID_DATE"
INVALID_PERIOD: Final = "INVALID_PERIOD"
UNKNOWN_PERIOD: Final = "UNKNOWN_PERIOD"
INVALID_YEAR: Final = "INVALID_YEAR"
INVALID_DECIMAL: Final = "INVALID_DECIMAL"
INVALID_INTEGER: Final = "INVALID_INTEGER"
INVALID_TEXT: Final = "INVALID_TEXT"
AMOUNT_OUT_OF_RANGE: Final = "AMOUNT_OUT_OF_RANGE"
NEGATIVE_AMOUNT: Final = "NEGATIVE_AMOUNT"
# Отрицательный расход: знак меняет экономист, импорт его не исправляет (D142).
NEGATIVE_EXPENSE_AMOUNT: Final = "NEGATIVE_EXPENSE_AMOUNT"
NEGATIVE_VALUE: Final = "NEGATIVE_VALUE"
INVALID_SHIFT_RULE: Final = "INVALID_SHIFT_RULE"

# --- Справочники ---
UNKNOWN_CATEGORY: Final = "UNKNOWN_CATEGORY"
UNKNOWN_GROUP: Final = "UNKNOWN_GROUP"
UNKNOWN_SITE: Final = "UNKNOWN_SITE"
UNKNOWN_PERSONNEL_GROUP: Final = "UNKNOWN_PERSONNEL_GROUP"
UNKNOWN_LIMIT_ARTICLE: Final = "UNKNOWN_LIMIT_ARTICLE"
UNKNOWN_GGE_GROUP: Final = "UNKNOWN_GGE_GROUP"
# Одноимённые записи справочника: однозначное сопоставление невозможно, угадывать нельзя.
AMBIGUOUS_CATEGORY: Final = "AMBIGUOUS_CATEGORY"
AMBIGUOUS_GROUP: Final = "AMBIGUOUS_GROUP"
AMBIGUOUS_SITE: Final = "AMBIGUOUS_SITE"
AMBIGUOUS_PERSONNEL_GROUP: Final = "AMBIGUOUS_PERSONNEL_GROUP"
AMBIGUOUS_LIMIT_ARTICLE: Final = "AMBIGUOUS_LIMIT_ARTICLE"
AMBIGUOUS_GGE_GROUP: Final = "AMBIGUOUS_GGE_GROUP"
INACTIVE_CATEGORY: Final = "INACTIVE_CATEGORY"
INACTIVE_SITE: Final = "INACTIVE_SITE"
INACTIVE_PERSONNEL_GROUP: Final = "INACTIVE_PERSONNEL_GROUP"
INACTIVE_LIMIT_ARTICLE: Final = "INACTIVE_LIMIT_ARTICLE"
INACTIVE_GGE_GROUP: Final = "INACTIVE_GGE_GROUP"
CATEGORY_GROUP_MISMATCH: Final = "CATEGORY_GROUP_MISMATCH"
MISSING_SITE: Final = "MISSING_SITE"

# --- Правила набора строк ---
DUPLICATE_ROW: Final = "DUPLICATE_ROW"
PLAN_LEVEL_CONFLICT: Final = "PLAN_LEVEL_CONFLICT"
MIXED_AS_OF_DATE: Final = "MIXED_AS_OF_DATE"

# --- Лимиты и ГГЭ, шаблон LIMITS_INPUT v2 (фаза 2.3B, D117) ---
# Ошибки: строка или файл не принимаются.
INVALID_BUDGET: Final = "INVALID_BUDGET"
INVALID_HISTORICAL_DATE: Final = "INVALID_HISTORICAL_DATE"
INVALID_GGE_LIMIT: Final = "INVALID_GGE_LIMIT"
LIMIT_MAPPING_MISSING: Final = "LIMIT_MAPPING_MISSING"
LIMIT_MAPPING_UNCONFIRMED: Final = "LIMIT_MAPPING_UNCONFIRMED"
# Предупреждения: значение принято, но требует внимания перед применением.
BUDGET_MISSING: Final = "BUDGET_MISSING"
HISTORICAL_ACTUAL_MISSING: Final = "HISTORICAL_ACTUAL_MISSING"
LIMIT_NOTE_PRESENT: Final = "LIMIT_NOTE_PRESENT"
GGE_ADJUSTMENT: Final = "GGE_ADJUSTMENT"
GGE_ADJUSTMENT_NOTE_MISSING: Final = "GGE_ADJUSTMENT_NOTE_MISSING"
GGE_LIMIT_MISSING: Final = "GGE_LIMIT_MISSING"
GGE_GROUP_WITHOUT_ARTICLES: Final = "GGE_GROUP_WITHOUT_ARTICLES"

# --- Год загрузки лимитов, шаблон LIMITS_INPUT v3 (фаза 2.5E, D145) ---
# Год задаёт пользователь при загрузке; из «Даты актуальности» он больше не выводится.
LIMITS_YEAR_REQUIRED: Final = "LIMITS_YEAR_REQUIRED"
LIMITS_YEAR_MISMATCH: Final = "LIMITS_YEAR_MISMATCH"
# Предупреждение: файл прежней версии принят, но его «Дата актуальности» больше не
# определяет ни год загрузки, ни актуальность в BI.
LIMITS_AS_OF_DATE_DEPRECATED: Final = "LIMITS_AS_OF_DATE_DEPRECATED"

# --- Применение данных (этап 4B) ---
PERIOD_CLOSED: Final = "PERIOD_CLOSED"
APPLY_FAILED: Final = "APPLY_FAILED"
SCOPE_UNDETERMINED: Final = "SCOPE_UNDETERMINED"
DUPLICATE_FILE: Final = "DUPLICATE_FILE"

# --- Загрузка через Admin API (этап 11) ---
# Новое название версии плана уже занято другой версией того же года.
PLAN_VERSION_CONFLICT: Final = "PLAN_VERSION_CONFLICT"

# --- Перенос исторических данных (этап 4B.2) ---
AS_OF_DATE_UNCONFIRMED: Final = "AS_OF_DATE_UNCONFIRMED"
LEGACY_PLACEHOLDER_ROW: Final = "LEGACY_PLACEHOLDER_ROW"
LEGACY_OUT_OF_SCOPE_ROW: Final = "LEGACY_OUT_OF_SCOPE_ROW"
LEGACY_CONSTANT_WITHOUT_SOURCE: Final = "LEGACY_CONSTANT_WITHOUT_SOURCE"

# Все коды: имя константы = её значение.
ALL_ERROR_CODES: Final[frozenset[str]] = frozenset(
    value for name, value in list(globals().items()) if isinstance(value, str) and name == value
)
