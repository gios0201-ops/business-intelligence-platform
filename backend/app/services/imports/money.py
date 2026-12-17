"""Денежные величины импорта: перевод млн ₽ → ₽ (D4.a, D4.b).

В БД деньги хранятся в рублях `numeric(18,2)`, пользовательские финансовые шаблоны
заполняются в млн ₽. Конвертация выполняется только через `Decimal`: `float` не
используется нигде, включая промежуточные вычисления.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import Final

MLN_MULTIPLIER: Final = Decimal("1000000")
RUB_EXPONENT: Final = Decimal("0.01")

# numeric(18,2) = 18 значащих цифр, из них 2 дробные.
MAX_RUB: Final = Decimal("9999999999999999.99")
# Порог, за которым quantize уже бессмыслен: значение заведомо не помещается в numeric(18,2).
_ABSURD_RUB: Final = Decimal("1E+17")


class AmountOutOfRangeError(ValueError):
    """Сумма в рублях не помещается в numeric(18,2)."""


def mln_to_rub(value: Decimal) -> Decimal:
    """Переводит млн ₽ в рубли с округлением до копейки (ROUND_HALF_UP)."""
    if not isinstance(value, Decimal):
        raise TypeError(f"ожидается Decimal, получено {type(value).__name__}")
    raw = value * MLN_MULTIPLIER
    # Проверка до quantize: иначе очень большое число вызовет InvalidOperation вместо
    # понятной доменной ошибки.
    if abs(raw) >= _ABSURD_RUB:
        raise AmountOutOfRangeError(str(raw))
    rub = raw.quantize(RUB_EXPONENT, rounding=ROUND_HALF_UP)
    if abs(rub) > MAX_RUB:
        raise AmountOutOfRangeError(str(rub))
    return rub


def fits_numeric_18_2(value: Decimal) -> bool:
    """Помещается ли сумма в рублях в numeric(18,2)."""
    return abs(value) <= MAX_RUB
