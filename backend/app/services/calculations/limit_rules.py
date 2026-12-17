"""Правила расчёта лимитов и ГГЭ (фаза 2.3C, D118–D123) — чистые функции без БД.

* Факт статьи — активная версия `FIN_FACT` по **подтверждённому** маппингу (D114). Правило
  применяется к месяцу факта, если действует в первый день месяца (границы `valid_from` и
  `valid_to` включительно, как `LimitMappingItem.valid_on` импорта), с долей `share` и только к
  площадке правила, если она задана (D119).
* Исторический факт покрывает данные по свою дату включительно; месяц факта добавляется, если
  начинается не раньше этой даты (D120). «Факт на 01.01.2026» — граница на начало января: январь
  входит. Дата внутри месяца — месяц не входит, у статьи признак.
* Статья сравнивает с бюджетом **накопленный** факт — исторический + текущий (L3, D121).
  Группа ГГЭ сравнивает сумму накопленных фактов статей-членов с итоговым лимитом загрузки;
  корректировка источника в расчёте не участвует (D117, D122).
* `None` — «данных нет» и никогда не подменяется нулём; ноль — настоящее значение.

Проблемы данных Phase 2.3A (DQ-A1/A2/A3) здесь не исправляются и не компенсируются: расчёт
честно работает от активной версии факта и меняется вместе с ней.
"""

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

from app.services.calculations.dto import (
    LIMIT_STATUS_EXCEEDED,
    LIMIT_STATUS_NO_DATA,
    LIMIT_STATUS_WITHIN,
    GgeMeasures,
    LimitMeasures,
    percent,
)
from app.services.calculations.queries import LimitMappingRef

MONEY_EXPONENT: Final = Decimal("0.01")
ZERO: Final = Decimal(0)
# Подсветка малого остатка (метрика L3): остаток бюджета меньше 10 % — предупреждение.
WARNING_REMAINING_PCT: Final = Decimal(10)

# Почему статья не получила статус (порядок проверки — порядок констант).
REASON_NO_LIMITS_INPUT: Final = "NO_LIMITS_INPUT"
REASON_NOT_IN_LIMITS_INPUT: Final = "NOT_IN_LIMITS_INPUT"
REASON_NO_BUDGET: Final = "NO_BUDGET"
REASON_ZERO_BUDGET: Final = "ZERO_BUDGET"
REASON_NO_CONFIRMED_MAPPING: Final = "NO_CONFIRMED_MAPPING"
REASON_NO_FACT_PERIODS: Final = "NO_FACT_PERIODS"
REASON_NO_HISTORICAL_ACTUAL: Final = "NO_HISTORICAL_ACTUAL"
# Почему группа ГГЭ не получила статус.
REASON_NO_GGE_LIMIT: Final = "NO_GGE_LIMIT"
REASON_EMPTY_GROUP: Final = "EMPTY_GROUP"
REASON_MEMBER_NO_DATA: Final = "MEMBER_NO_DATA"

# Признаки даты исторического факта, при которых окно факта может быть неточным.
FLAG_HISTORICAL_DATE_MISSING: Final = "HISTORICAL_DATE_MISSING"
FLAG_HISTORICAL_DATE_NOT_MONTH_BOUNDARY: Final = "HISTORICAL_DATE_NOT_MONTH_BOUNDARY"

# Вклад в факт статьи: статья → период → категория → сумма (точная, до округления).
Contributions = dict[int, dict[int, dict[int, Decimal]]]


def money(value: Decimal) -> Decimal:
    """Сумма в рублях до копейки (ROUND_HALF_UP, как перевод млн ₽ при импорте)."""
    return value.quantize(MONEY_EXPONENT, rounding=ROUND_HALF_UP)


def period_start(period_id: int) -> date:
    """Первый день месяца `yyyymm`."""
    return date(period_id // 100, period_id % 100, 1)


def fact_window(periods: Sequence[int], historical_date: date | None) -> tuple[int, ...]:
    """Месяцы, факт которых добавляется к историческому (D120).

    Месяц входит, если его первый день не раньше даты исторического факта. Без даты — все
    месяцы: исторический факт считается относящимся к периоду до года лимитов.
    """
    if historical_date is None:
        return tuple(periods)
    return tuple(period for period in periods if period_start(period) >= historical_date)


def historical_date_flags(
    historical_actual: Decimal | None, historical_date: date | None
) -> tuple[str, ...]:
    """Признаки, при которых граница исторического факта не совпадает с границей месяца."""
    if historical_actual is None:
        return ()
    if historical_date is None:
        return (FLAG_HISTORICAL_DATE_MISSING,)
    is_first_day = historical_date.day == 1
    is_last_day = (historical_date + timedelta(days=1)).day == 1
    if not (is_first_day or is_last_day):
        # Дни месяца после даты не попадут ни в исторический факт, ни в факт BI.
        return (FLAG_HISTORICAL_DATE_NOT_MONTH_BOUNDARY,)
    return ()


def rule_valid_in(rule: LimitMappingRef, period_id: int) -> bool:
    """Правило действует в месяце: в его первый день, границы включительно (D119)."""
    start = period_start(period_id)
    return rule.valid_from <= start and (rule.valid_to is None or start <= rule.valid_to)


def rule_applies(rule: LimitMappingRef, period_id: int, site_id: int | None) -> bool:
    """Правило относится к строке факта: срок действия и площадка правила, если она задана."""
    return rule_valid_in(rule, period_id) and (rule.site_id is None or rule.site_id == site_id)


def mapped_contributions(
    facts: Mapping[tuple[int, int, int | None], Decimal], rules: Sequence[LimitMappingRef]
) -> Contributions:
    """Факт по категориям и площадкам → вклад в статьи лимитов с долей правила.

    Одна строка факта может войти в несколько статей только через правила с долей меньше
    единицы (ограничение исключения маппинга запрещает целую категорию в двух статьях).
    """
    by_category: dict[int, list[LimitMappingRef]] = {}
    for rule in rules:
        by_category.setdefault(rule.category_id, []).append(rule)
    result: Contributions = {}
    for (period_id, category_id, site_id), amount in facts.items():
        for rule in by_category.get(category_id, ()):
            if not rule_applies(rule, period_id, site_id):
                continue
            months = result.setdefault(rule.limit_article_id, {})
            categories = months.setdefault(period_id, {})
            categories[category_id] = categories.get(category_id, ZERO) + amount * rule.share
    return result


def has_mapping_in(rules: Sequence[LimitMappingRef], periods: Sequence[int]) -> bool:
    """Есть ли у статьи подтверждённое правило, действующее хотя бы в одном месяце года."""
    return any(rule_valid_in(rule, period) for rule in rules for period in periods)


def current_actual(
    months: Mapping[int, Mapping[int, Decimal]],
    periods: Sequence[int],
    window: Sequence[int],
) -> tuple[Decimal | None, tuple[int, ...]]:
    """Факт статьи за месяцы набора внутри окна и сами эти месяцы.

    Нет ни одного месяца в наборе — `None`: факта нет, это не ноль. Месяцы есть, а строк
    по категориям статьи нет — 0,00: месяц закрыт или открыт, оплат не было.
    """
    if not periods:
        return None, ()
    allowed = set(window)
    used = tuple(period for period in periods if period in allowed)
    total = sum((sum(months.get(period, {}).values(), ZERO) for period in used), ZERO)
    return money(total), used


def article_measures(
    *,
    periods: Sequence[int],
    window: Sequence[int],
    months: Mapping[int, Mapping[int, Decimal]],
    has_input: bool,
    in_input: bool,
    has_mapping: bool,
    historical_actual: Decimal | None,
    budget: Decimal | None,
) -> LimitMeasures:
    """Показатели статьи за один набор месяцев (официальный или предварительный, D121)."""
    current, used = current_actual(months, periods, window)
    if not has_mapping:
        current, used = None, ()
    accumulated = (
        None if current is None or historical_actual is None else historical_actual + current
    )
    remaining = None if accumulated is None or budget is None else budget - accumulated
    positive = budget is not None and budget > 0
    utilization = percent(accumulated, budget) if positive else None
    remaining_pct = percent(remaining, budget) if positive else None

    if not has_input:
        reason: str | None = REASON_NO_LIMITS_INPUT
    elif not in_input:
        reason = REASON_NOT_IN_LIMITS_INPUT
    elif budget is None:
        reason = REASON_NO_BUDGET
    elif budget <= 0:
        reason = REASON_ZERO_BUDGET
    elif not has_mapping:
        reason = REASON_NO_CONFIRMED_MAPPING
    elif current is None:
        reason = REASON_NO_FACT_PERIODS
    elif historical_actual is None:
        reason = REASON_NO_HISTORICAL_ACTUAL
    else:
        reason = None

    if reason is not None or accumulated is None or budget is None:
        return LimitMeasures(
            current_actual=current,
            accumulated=accumulated,
            remaining=remaining,
            remaining_pct=None,
            utilization_pct=None,
            exceedance_pct=None,
            status=LIMIT_STATUS_NO_DATA,
            status_reason=reason,
            warning=None,
            periods=used,
        )
    exceeded = accumulated > budget
    return LimitMeasures(
        current_actual=current,
        accumulated=accumulated,
        remaining=remaining,
        remaining_pct=remaining_pct,
        utilization_pct=utilization,
        # В лимите превышение — ноль процентов, а не «нет данных» (D121).
        exceedance_pct=percent(accumulated - budget, budget) if exceeded else Decimal("0.00"),
        status=LIMIT_STATUS_EXCEEDED if exceeded else LIMIT_STATUS_WITHIN,
        status_reason=None,
        warning=remaining_pct is not None and remaining_pct < WARNING_REMAINING_PCT,
        periods=used,
    )


def gge_measures(
    *,
    has_input: bool,
    limit: Decimal | None,
    members: Sequence[tuple[str, LimitMeasures]],
) -> GgeMeasures:
    """Показатели группы ГГЭ за один набор месяцев (D116, D122).

    Строгая полнота: если хотя бы у одного члена группы нет накопленного факта, группа —
    `NO_DATA`. Нулевой факт члена — настоящее значение и полноту не нарушает.
    """
    missing = tuple(code for code, measures in members if measures.accumulated is None)
    currents = [measures.current_actual for _, measures in members]
    current = (
        sum((value for value in currents if value is not None), ZERO)
        if members and all(value is not None for value in currents)
        else None
    )
    accumulated = (
        sum(
            (measures.accumulated for _, measures in members if measures.accumulated is not None),
            ZERO,
        )
        if members and not missing
        else None
    )
    remaining = None if accumulated is None or limit is None else limit - accumulated
    positive = limit is not None and limit > 0

    if not has_input:
        reason: str | None = REASON_NO_LIMITS_INPUT
    elif limit is None or limit <= 0:
        reason = REASON_NO_GGE_LIMIT
    elif not members:
        reason = REASON_EMPTY_GROUP
    elif missing:
        reason = REASON_MEMBER_NO_DATA
    else:
        reason = None

    if reason is not None or accumulated is None or limit is None:
        return GgeMeasures(
            current_actual=current,
            accumulated=accumulated,
            remaining=remaining,
            utilization_pct=None,
            exceedance_pct=None,
            status=LIMIT_STATUS_NO_DATA,
            status_reason=reason,
            missing_members=missing,
        )
    exceeded = accumulated > limit
    return GgeMeasures(
        current_actual=current,
        accumulated=accumulated,
        remaining=remaining,
        utilization_pct=percent(accumulated, limit) if positive else None,
        exceedance_pct=percent(accumulated - limit, limit) if exceeded else Decimal("0.00"),
        status=LIMIT_STATUS_EXCEEDED if exceeded else LIMIT_STATUS_WITHIN,
        status_reason=None,
        missing_members=(),
    )
