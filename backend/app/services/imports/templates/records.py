"""Нормализованные записи импорта: результат разбора одной строки файла.

Записи готовы к записи в соответствующие таблицы, но на этапе 4A никуда не пишутся.
Денежные поля — рубли `Decimal` (D4.a), `row_no` — номер строки Excel для отчёта.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final

# Происхождение площадки строки факта (fact_finance.site_source).
SITE_SOURCE_EXPLICIT: Final = "EXPLICIT"
SITE_SOURCE_CATEGORY_DEFAULT: Final = "CATEGORY_DEFAULT"


@dataclass(frozen=True, slots=True)
class FinanceFactRecord:
    """Строка `fact_finance`. `period_id` уже учитывает сдвиг «Отнести к»."""

    row_no: int
    period_id: int
    operation_date: date
    shift_rule: int
    category_id: int
    site_id: int
    site_source: str
    amount_rub: Decimal
    description: str | None


@dataclass(frozen=True, slots=True)
class PlanFinanceRecord:
    """Строка `fact_plan_finance`. `category_id = None` — план уровня группы (D9)."""

    row_no: int
    period_id: int
    group_id: int
    category_id: int | None
    site_id: int | None
    amount_rub: Decimal


@dataclass(frozen=True, slots=True)
class HeadcountRecord:
    """Строка `fact_headcount`. `value = None` — значение не предоставлено (NULL ≠ 0)."""

    row_no: int
    period_id: int
    personnel_group_id: int
    measure: str
    value: Decimal | None


@dataclass(frozen=True, slots=True)
class OpeningBalanceRecord:
    """Строка `fact_opening_balance`; дата остатка — 1 января года."""

    row_no: int
    year: int
    site_id: int | None
    balance_date: date
    amount_rub: Decimal


@dataclass(frozen=True, slots=True)
class LimitInputRecord:
    """Строка `fact_limit_input`.

    `year` — год загрузки: у шаблона v3 его задаёт пользователь, у прежнего v2 он берётся из
    «Даты актуальности» файла (D145). Именно он определяет период, в котором загрузка станет
    активной версией; в строку таблицы год не пишется — он есть у батча.

    `as_of_date` — «Дата актуальности» файла v2. У v3 её нет (`None`): актуальность в BI стала
    отдельным параметром представления и датой из файла не задаётся.

    `gge_current_limit_rub` заполняет только извлечение исторической книги (лимит на статью);
    шаблон v2 задаёт ГГЭ на группу отдельной записью `GgeLimitInputRecord` (D117).
    """

    row_no: int
    limit_article_id: int
    year: int
    as_of_date: date | None
    budget_rub: Decimal | None
    gge_current_limit_rub: Decimal | None
    historical_actual_rub: Decimal | None
    historical_actual_as_of: date | None
    note: str | None


@dataclass(frozen=True, slots=True)
class GgeLimitInputRecord:
    """Строка `fact_gge_limit_input`: лимит ГГЭ группы и корректировка источника (D115)."""

    row_no: int
    gge_group_id: int
    gge_current_limit_rub: Decimal
    adjustment_rub: Decimal | None
    adjustment_note: str | None


@dataclass(frozen=True, slots=True)
class LimitActualSnapshotRecord:
    """Строка `fact_limit_actual_snapshot` (временная модель MVP, AR-3)."""

    row_no: int
    limit_article_id: int
    year: int
    as_of_date: date
    actual_year_rub: Decimal


ImportRecord = (
    FinanceFactRecord
    | PlanFinanceRecord
    | HeadcountRecord
    | OpeningBalanceRecord
    | LimitInputRecord
    | GgeLimitInputRecord
    | LimitActualSnapshotRecord
)
