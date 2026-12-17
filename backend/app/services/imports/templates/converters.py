"""Преобразование значений ячеек в типы домена.

Каждая функция либо возвращает значение, либо поднимает `CellValueError` со стабильным
кодом ошибки. Никаких «умных» догадок: неоднозначное значение отклоняется, а не
исправляется молча. Денежные значения проходят только через `Decimal` (D4.b).
"""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Final

from app.services.imports import errors
from app.services.imports.money import AmountOutOfRangeError, mln_to_rub
from app.services.imports.references import normalize_name
from app.services.imports.templates import spec

MIN_YEAR: Final = 2000
MAX_YEAR: Final = 2100

_DATE_FORMATS: Final = ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y")
_MONTH_FORMATS: Final = ("%m.%Y", "%Y-%m", "%m/%Y")
_NUMBER_RE: Final = re.compile(r"[+-]?\d+(\.\d+)?")
# Пробелы-разделители разрядов внутри числа (обычный, неразрывный, узкий неразрывный).
_NUMBER_SPACES: Final = ("\u00a0", "\u202f", "\u2009", " ")

_SHIFT_BY_NAME: Final = {normalize_name(label): value for label, value in spec.SHIFT_VALUES.items()}


class CellValueError(ValueError):
    """Значение ячейки не удалось привести к нужному типу."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def is_blank(value: Any) -> bool:
    """Пустая ячейка: нет значения или только пробельные символы."""
    if value is None:
        return True
    return isinstance(value, str) and not value.strip()


def _reject_bool(value: Any, code: str) -> None:
    # bool — подкласс int, иначе ИСТИНА/ЛОЖЬ молча превратились бы в 1/0.
    if isinstance(value, bool):
        raise CellValueError(code, "логическое значение не принимается")


def to_date(value: Any) -> date:
    """Дата ячейки или строка «дд.мм.гггг» / «гггг-мм-дд»."""
    _reject_bool(value, errors.INVALID_DATE)
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        for fmt in _DATE_FORMATS:
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(text).date()
        except ValueError as exc:
            raise CellValueError(
                errors.INVALID_DATE, "ожидается дата в формате дд.мм.гггг"
            ) from exc
    if isinstance(value, int | float | Decimal):
        raise CellValueError(
            errors.INVALID_DATE,
            "число не считается датой: отформатируйте ячейку как дату",
        )
    raise CellValueError(errors.INVALID_DATE, "ожидается дата в формате дд.мм.гггг")


def to_period_id(value: Any) -> int:
    """Период (месяц) → `period_id` вида yyyymm. День месяца значения не имеет."""
    _reject_bool(value, errors.INVALID_PERIOD)
    year: int
    month: int
    if isinstance(value, datetime | date):
        moment = value.date() if isinstance(value, datetime) else value
        year, month = moment.year, moment.month
    elif isinstance(value, str):
        text = value.strip()
        parsed: date | None = None
        for fmt in _MONTH_FORMATS:
            try:
                parsed = datetime.strptime(text, fmt).date()
                break
            except ValueError:
                continue
        if parsed is None:
            try:
                parsed = to_date(text)
            except CellValueError as exc:
                raise CellValueError(
                    errors.INVALID_PERIOD, "ожидается месяц: дата или «мм.гггг»"
                ) from exc
        year, month = parsed.year, parsed.month
    elif isinstance(value, int | float | Decimal):
        raise CellValueError(
            errors.INVALID_PERIOD,
            "число не считается периодом: укажите любую дату нужного месяца",
        )
    else:
        raise CellValueError(errors.INVALID_PERIOD, "ожидается месяц: дата или «мм.гггг»")

    if not MIN_YEAR <= year <= MAX_YEAR:
        raise CellValueError(errors.INVALID_PERIOD, f"год вне диапазона {MIN_YEAR}–{MAX_YEAR}")
    return year * 100 + month


def to_year(value: Any) -> int:
    """Год числом; дата не принимается, чтобы не гадать о значении дня и месяца."""
    _reject_bool(value, errors.INVALID_YEAR)
    if isinstance(value, datetime | date):
        raise CellValueError(errors.INVALID_YEAR, "ожидается год числом, а не дата")
    if isinstance(value, int):
        year = value
    elif isinstance(value, float | Decimal):
        number = Decimal(str(value))
        if number != number.to_integral_value():
            raise CellValueError(errors.INVALID_YEAR, "год должен быть целым числом")
        year = int(number)
    elif isinstance(value, str):
        text = value.strip()
        if not text.isdigit():
            raise CellValueError(errors.INVALID_YEAR, "ожидается год числом")
        year = int(text)
    else:
        raise CellValueError(errors.INVALID_YEAR, "ожидается год числом")

    if not MIN_YEAR <= year <= MAX_YEAR:
        raise CellValueError(errors.INVALID_YEAR, f"год вне диапазона {MIN_YEAR}–{MAX_YEAR}")
    return year


def _decimal_from_string(raw: str) -> Decimal:
    text = raw.strip()
    if "%" in text:
        raise CellValueError(errors.INVALID_DECIMAL, "процентные значения не принимаются")
    compact = text
    for space in _NUMBER_SPACES:
        compact = compact.replace(space, "")
    if "," in compact and "." in compact:
        raise CellValueError(errors.INVALID_DECIMAL, "используйте один разделитель дробной части")
    compact = compact.replace(",", ".")
    if not _NUMBER_RE.fullmatch(compact):
        raise CellValueError(errors.INVALID_DECIMAL, "ожидается число")
    try:
        return Decimal(compact)
    except InvalidOperation as exc:  # pragma: no cover - регулярное выражение уже проверило
        raise CellValueError(errors.INVALID_DECIMAL, "ожидается число") from exc


def to_decimal(value: Any) -> Decimal:
    """Число ячейки как `Decimal`. `float` немедленно переводится через строку."""
    _reject_bool(value, errors.INVALID_DECIMAL)
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        # str(float) даёт кратчайшее представление, совпадающее с показанным в Excel.
        return Decimal(str(value))
    if isinstance(value, str):
        return _decimal_from_string(value)
    raise CellValueError(errors.INVALID_DECIMAL, "ожидается число")


def to_money_rub(value: Any) -> Decimal:
    """Сумма в млн ₽ → рубли `numeric(18,2)` (D4.b)."""
    amount_mln = to_decimal(value)
    try:
        return mln_to_rub(amount_mln)
    except AmountOutOfRangeError as exc:
        raise CellValueError(
            errors.AMOUNT_OUT_OF_RANGE,
            "сумма в рублях не помещается в numeric(18,2)",
        ) from exc


def to_count(value: Any) -> Decimal:
    """Численность: целое неотрицательное значение."""
    _reject_bool(value, errors.INVALID_INTEGER)
    if isinstance(value, datetime | date):
        raise CellValueError(errors.INVALID_INTEGER, "ожидается целое число")
    number = to_decimal(value)
    if number != number.to_integral_value():
        raise CellValueError(errors.INVALID_INTEGER, "значение должно быть целым")
    if number < 0:
        raise CellValueError(errors.NEGATIVE_VALUE, "численность не может быть отрицательной")
    return number.to_integral_value()


def to_text(value: Any) -> str:
    """Текст с обрезкой только внешних пробелов; внутренние сохраняются."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool):
        raise CellValueError(errors.INVALID_TEXT, "логическое значение не принимается")
    if isinstance(value, int):
        return str(value)
    raise CellValueError(errors.INVALID_TEXT, "ожидается текст")


def to_shift_rule(value: Any) -> int:
    """«Отнести к» → сдвиг −1 / 0 / +1 (D15)."""
    if isinstance(value, str):
        shift = _SHIFT_BY_NAME.get(normalize_name(value))
        if shift is not None:
            return shift
    allowed = ", ".join(f"«{label}»" for label in spec.SHIFT_LABELS)
    raise CellValueError(errors.INVALID_SHIFT_RULE, f"допустимые значения: {allowed}")


CONVERTERS: Final = {
    spec.KIND_DATE: to_date,
    spec.KIND_PERIOD: to_period_id,
    spec.KIND_YEAR: to_year,
    spec.KIND_MONEY: to_money_rub,
    spec.KIND_COUNT: to_count,
    spec.KIND_TEXT: to_text,
    spec.KIND_SHIFT: to_shift_rule,
}
