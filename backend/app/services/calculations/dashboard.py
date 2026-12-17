"""Оркестратор набора расчётов одного запроса Dashboard.

Строит один `CalculationContext` и передаёт его всем расчётам, поэтому результат
согласован: справочники, статусы периодов и активные версии данных прочитаны один раз и
одинаковы во всех частях ответа (D47).

Оркестратор не содержит расчётной логики — только последовательность вызовов. Блоки
аналитики (сравнение периодов, драйверы, сортировки, утверждения) строятся из уже
прочитанных агрегатов и новых обращений к БД не делают: факт и план года загружены
целиком одним запросом каждый.

Фильтр по группе и категории сужает финансовые блоки. Денежный поток и численность ему не
подчиняются: остаток и штат относятся к организации целиком (см. `selection`).
"""

from sqlalchemy import Connection

from app.services.calculations.cashflow import cashflow_from_context
from app.services.calculations.comparison import (
    ComparisonTarget,
    comparison_of,
    resolve_comparison,
)
from app.services.calculations.context import CalculationContext, build_calculation_context
from app.services.calculations.drivers import (
    DEFAULT_RANKING_LIMIT,
    Drivers,
    comparison_drivers,
    rankings_of,
    variance_drivers,
)
from app.services.calculations.dto import DashboardCalculations
from app.services.calculations.dynamics import dynamics_from_context
from app.services.calculations.finance import finance_summary_from_context, ytd_summary_from_context
from app.services.calculations.headcount import headcount_from_context
from app.services.calculations.insights import alerts_of, insights_of
from app.services.calculations.limits import limits_from_context
from app.services.calculations.plan_fact import plan_fact_from_context
from app.services.calculations.quality import data_quality_from_context
from app.services.calculations.selection import Selection, all_of
from app.services.calculations.structures import structures_from_context
from app.services.calculations.top_expenses import DEFAULT_LIMIT, top_expenses_from_context


def dashboard_from_context(
    context: CalculationContext,
    *,
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
    selection: Selection | None = None,
    compare: ComparisonTarget | None = None,
    top_limit: int = DEFAULT_LIMIT,
    ranking_limit: int = DEFAULT_RANKING_LIMIT,
) -> DashboardCalculations:
    """Все расчёты Dashboard на одном контексте.

    База сравнения выбирается один раз и общая для блока сравнения, драйверов изменения,
    рейтингов роста и снижения и утверждений: все они говорят об одном и том же периоде B.
    """
    chosen = selection or all_of(context.groups, context.categories)
    period = context.period_context(month, quarter=quarter, period_range=period_range)
    resolved = resolve_comparison(context, period, compare)

    finance = finance_summary_from_context(
        context, month=month, quarter=quarter, period_range=period_range, selection=chosen
    )
    comparison = comparison_of(context, period, resolved, chosen)
    drivers = Drivers(
        variance=variance_drivers(context, period, chosen),
        comparison=comparison_drivers(context, period, resolved.base, chosen),
    )
    quality = data_quality_from_context(context, period)

    return DashboardCalculations(
        year=context.year,
        month=month,
        quarter=quarter,
        period_range=period_range,
        finance=finance,
        plan_fact=plan_fact_from_context(
            context, month=month, quarter=quarter, period_range=period_range, selection=chosen
        ),
        cashflow=cashflow_from_context(context, month=month, period_range=period_range),
        structures=structures_from_context(
            context, month=month, quarter=quarter, period_range=period_range, selection=chosen
        ),
        top_expenses=top_expenses_from_context(
            context,
            month=month,
            quarter=quarter,
            period_range=period_range,
            limit=top_limit,
            selection=chosen,
        ),
        dynamics=dynamics_from_context(context, selection=chosen),
        headcount=headcount_from_context(context, month=month, period_range=period_range),
        limits=limits_from_context(context),
        period=context.period_ref(period),
        ytd=ytd_summary_from_context(
            context, month=month, quarter=quarter, period_range=period_range, selection=chosen
        ),
        comparison=comparison,
        drivers=drivers,
        rankings=rankings_of(drivers, limit=ranking_limit),
        data_quality=quality,
        insights=insights_of(
            finance=finance,
            comparison=comparison,
            drivers=drivers,
            has_fact=period.has_fact,
            preliminary=period.is_preliminary,
        ),
        alerts=alerts_of(
            finance=finance,
            comparison=comparison,
            quality=quality,
            has_fact=period.has_fact,
            preliminary=period.is_preliminary,
        ),
        filters={"group": chosen.group_code, "category": chosen.category_code},
    )


def calculate_dashboard(
    connection: Connection,
    *,
    year: int,
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
    selection: Selection | None = None,
    compare: ComparisonTarget | None = None,
    top_limit: int = DEFAULT_LIMIT,
) -> DashboardCalculations:
    """Строит контекст года и выполняет весь набор расчётов."""
    return dashboard_from_context(
        build_calculation_context(connection, year=year),
        month=month,
        quarter=quarter,
        period_range=period_range,
        selection=selection,
        compare=compare,
        top_limit=top_limit,
    )
