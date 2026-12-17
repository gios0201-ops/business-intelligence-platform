"""Детализация факта: от показателя к строкам, из которых он сложился.

Блок отвечает на вопрос «какие именно строки дали эту сумму» и ничего не пересчитывает:
строки берутся из того же снимка активных версий, что и агрегаты, поэтому сумма страницы
складывается в те же числа, что показаны в план-факте.

Глубже строки факта детализации не существует: `operation_date` в источнике фактически
месячная (все операции датированы первым числом), поэтому никакой суточной аналитики
здесь нет и не выдумывается.

Периоды берутся те же, что и у факта в выбранном режиме: месяц `NO_DATA` в детализацию не
попадает, а не показывается пустым нулём.
"""

from typing import Final

from app.services.calculations import queries
from app.services.calculations.context import CalculationContext
from app.services.calculations.dto import FactDetailRow, FactDetails
from app.services.calculations.selection import Selection, all_of

DEFAULT_LIMIT: Final = 50
MAX_LIMIT: Final = 500


def details_from_context(
    context: CalculationContext,
    *,
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
    selection: Selection | None = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
) -> FactDetails:
    """Страница строк факта выбранного периода с учётом фильтра."""
    if limit <= 0 or limit > MAX_LIMIT:
        raise ValueError(f"размер страницы вне диапазона 1–{MAX_LIMIT}: {limit}")
    if offset < 0:
        raise ValueError(f"смещение не может быть отрицательным: {offset}")

    period = context.period_context(month, quarter=quarter, period_range=period_range)
    chosen = selection or all_of(context.groups, context.categories)
    active = context.active_pairs(queries.DATASET_FIN_FACT)
    periods = period.fact_periods
    category_ids = sorted(chosen.category_ids) if chosen.is_filtered else None

    total = queries.count_fact_rows(
        context.connection, active, periods=periods, category_ids=category_ids
    )
    rows = queries.fact_rows(
        context.connection,
        active,
        periods=periods,
        category_ids=category_ids,
        limit=limit,
        offset=offset,
    )
    return FactDetails(
        metadata=context.metadata(period),
        period=context.period_ref(period),
        total_rows=total,
        limit=limit,
        offset=offset,
        rows=tuple(
            FactDetailRow(
                period_id=row.period_id,
                operation_date=row.operation_date,
                group_code=row.group_code,
                group_name=row.group_name,
                category_code=row.category_code,
                category_name=row.category_name,
                site_code=row.site_code,
                site_name=row.site_name,
                amount=row.amount_rub,
                source_ref=row.source_ref,
                description=row.description,
            )
            for row in rows
        ),
        filters={"group": chosen.group_code, "category": chosen.category_code},
    )
