"""Канонический синтетический год: все расчёты против независимого оракула (этап 5B).

Сравнение идёт на уровне внутренних DTO (`Decimal`); JSON-представление того же года
проверяется в `test_calculations_contract.py`.
"""

from decimal import Decimal

from sqlalchemy import Connection

from app.services.calculations import (
    cashflow,
    dynamics,
    finance,
    headcount,
    limits,
    plan_fact,
    structures,
    top_expenses,
)
from app.services.calculations.context import build_calculation_context
from app.services.calculations.dashboard import calculate_dashboard
from app.services.calculations.dto import Cashflow, Metrics, Structure
from tests.integration import synthetic_year_oracle as oracle
from tests.integration.synthetic_year import SyntheticYear

YEAR = oracle.YEAR


def month_label(period_id: int | None) -> str | None:
    return None if period_id is None else f"{period_id // 100}-{period_id % 100:02d}"


def metrics_tuple(metrics: Metrics) -> tuple[Decimal | str | None, ...]:
    return (
        metrics.fact,
        metrics.plan,
        metrics.variance_amount,
        metrics.variance_pct,
        metrics.progress_pct,
        metrics.pct_reason,
    )


def expected(values: tuple[str | None, ...]) -> tuple[Decimal | None, ...]:
    return tuple(oracle.dec(value) for value in values)


def expected_metrics(values: tuple[str | None, ...]) -> tuple[Decimal | str | None, ...]:
    """Кортеж метрик оракула: пять чисел и причина D59 (без шестого элемента — причины нет)."""
    amounts, reason = values[:5], (values[5] if len(values) > 5 else None)
    return (*expected(amounts), reason)


# --- A/F. Периоды и граница YTD ------------------------------------------------------


def test_period_statuses_and_ytd_boundary(conn: Connection, synthetic_year: SyntheticYear) -> None:
    context = build_calculation_context(conn, year=YEAR)
    period = context.period_context()

    assert {month_label(p): context.statuses_for("FIN_FACT")[p] for p in context.periods} == (
        oracle.STATUSES
    )
    assert {
        month_label(p): context.statuses_for("HEADCOUNT_FACT")[p] for p in context.periods
    } == oracle.STATUSES
    assert month_label(period.last_closed_period) == oracle.LAST_CLOSED
    assert tuple(month_label(p) for p in period.closed_periods_ytd) == oracle.YTD_PERIODS
    assert synthetic_year.year == YEAR


# --- A/B/C. Сводка финансов ------------------------------------------------------------


def test_ytd_finance_summary_by_group(conn: Connection, synthetic_year: SyntheticYear) -> None:
    summary = finance.calculate_finance_summary(conn, year=YEAR)

    assert [group.code for group in summary.groups] == list(oracle.GROUPS)
    for group in summary.groups:
        assert metrics_tuple(group.metrics) == expected_metrics(oracle.YTD_GROUPS[group.code]), (
            group.code
        )


def test_ytd_totals(conn: Connection, synthetic_year: SyntheticYear) -> None:
    summary = finance.calculate_finance_summary(conn, year=YEAR)

    assert metrics_tuple(summary.total_income) == expected_metrics(oracle.YTD_TOTALS["income"])
    assert metrics_tuple(summary.total_expenses) == expected_metrics(oracle.YTD_TOTALS["expenses"])
    assert metrics_tuple(summary.net_cashflow) == expected_metrics(
        oracle.YTD_TOTALS["net_cashflow"]
    )


def test_full_year_plan(conn: Connection, synthetic_year: SyntheticYear) -> None:
    summary = finance.calculate_finance_summary(conn, year=YEAR)

    assert {item.code: item.metrics.plan for item in summary.full_year_plan} == {
        code: oracle.dec(value) for code, value in oracle.FULL_YEAR_PLAN.items()
    }
    assert all(item.metrics.fact is None for item in summary.full_year_plan)


def test_monthly_fact_and_plan_for_all_months(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    context = build_calculation_context(conn, year=YEAR)

    for month in range(1, 13):
        label = f"{YEAR}-{month:02d}"
        summary = finance.finance_summary_from_context(context, month=month)
        by_code = {group.code: group.metrics for group in summary.groups}
        assert {code: by_code[code].fact for code in oracle.GROUPS} == {
            code: oracle.dec(value) for code, value in oracle.MONTHLY_FACT[label].items()
        }, label
        assert {code: by_code[code].plan for code in oracle.GROUPS} == {
            code: oracle.dec(value) for code, value in oracle.MONTHLY_PLAN[label].items()
        }, label
        assert summary.metadata.period_status == oracle.STATUSES[label]


def test_superseded_and_draft_versions_are_invisible(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    february = finance.calculate_finance_summary(conn, year=YEAR, month=2)
    january = finance.calculate_finance_summary(conn, year=YEAR, month=1)

    # Вытесненная версия февраля дала бы доходы 1700; черновой план — 99999.
    assert february.group("INCOME").metrics.fact == Decimal("1000.00")
    assert january.group("INCOME").metrics.plan == Decimal("1200.00")
    assert january.metadata.plan_version_code == oracle.PLAN_VERSION_CODE


def test_plan_zero_and_missing_plan(conn: Connection, synthetic_year: SyntheticYear) -> None:
    january = finance.calculate_finance_summary(conn, year=YEAR, month=1)
    february = finance.calculate_finance_summary(conn, year=YEAR, month=2)

    assert metrics_tuple(january.group("OTHER").metrics) == expected_metrics(oracle.JANUARY_OTHER)
    assert metrics_tuple(february.group("OTHER").metrics) == expected_metrics(oracle.FEBRUARY_OTHER)
    assert metrics_tuple(february.group("PERSONNEL").metrics) == expected_metrics(
        oracle.FEBRUARY_PERSONNEL
    )


def test_open_and_no_data_months(conn: Connection, synthetic_year: SyntheticYear) -> None:
    april = finance.calculate_finance_summary(conn, year=YEAR, month=4)
    may = finance.calculate_finance_summary(conn, year=YEAR, month=5)

    assert april.metadata.preliminary is True
    assert metrics_tuple(april.group("INCOME").metrics) == expected_metrics(oracle.APRIL_INCOME)
    assert may.metadata.preliminary is False
    assert may.metadata.period_status == "NO_DATA"
    assert metrics_tuple(may.group("INCOME").metrics) == expected_metrics(oracle.MAY_INCOME)


def test_plan_fact_tree(conn: Connection, synthetic_year: SyntheticYear) -> None:
    breakdown = plan_fact.calculate_plan_fact(conn, year=YEAR)
    groups = {group.code: group for group in breakdown.groups}

    assert {code: group.plan_level for code, group in groups.items()} == oracle.PLAN_LEVELS_YTD
    for group_code, categories in oracle.CATEGORIES_YTD.items():
        actual = {item.code: metrics_tuple(item.metrics) for item in groups[group_code].categories}
        assert actual == {code: expected_metrics(values) for code, values in categories.items()}
        assert metrics_tuple(groups[group_code].metrics) == expected_metrics(
            oracle.YTD_GROUPS[group_code]
        )


# --- D. Денежный поток ------------------------------------------------------------------


CashflowRow = tuple[str, str, bool, str | None, str | None, str | None, str | None, str | None]


def cashflow_rows(result: Cashflow) -> tuple[tuple[object, ...], ...]:
    return tuple(
        (
            month_label(item.period_id),
            item.status,
            item.preliminary,
            item.opening_balance,
            item.income,
            item.expenses,
            item.net_cashflow,
            item.closing_balance,
        )
        for item in result.periods
    )


def expected_cashflow(rows: tuple[CashflowRow, ...]) -> tuple[tuple[object, ...], ...]:
    return tuple(
        (label, status, preliminary, *(oracle.dec(value) for value in amounts))
        for label, status, preliminary, *amounts in rows
    )


def test_cashflow_ytd_chain(conn: Connection, synthetic_year: SyntheticYear) -> None:
    result = cashflow.calculate_cashflow(conn, year=YEAR)

    assert cashflow_rows(result) == expected_cashflow(oracle.CASHFLOW_YTD)
    assert result.opening_balance == oracle.dec(oracle.OPENING_BALANCE)
    assert result.closing_balance == oracle.dec(oracle.CASHFLOW_YTD_CLOSING)
    assert result.opening_balance_confirmed is False


def test_cashflow_open_month_is_preliminary(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    result = cashflow.calculate_cashflow(conn, year=YEAR, month=4)

    assert cashflow_rows(result) == expected_cashflow(oracle.CASHFLOW_APRIL)
    assert result.metadata.preliminary is True
    # Остаток на начало — конец закрытой цепочки январь–март, на конец — предварительный.
    assert result.opening_balance == Decimal("1600.00")
    assert result.closing_balance == Decimal("1390.00")


def test_cashflow_closed_month_keeps_chain_balances(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    result = cashflow.calculate_cashflow(conn, year=YEAR, month=3)

    assert cashflow_rows(result) == expected_cashflow(oracle.CASHFLOW_YTD[2:3])
    assert result.opening_balance == Decimal("1830.00")
    assert result.closing_balance == Decimal("1600.00")


def test_cashflow_no_data_month_has_no_balance(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    result = cashflow.calculate_cashflow(conn, year=YEAR, month=5)

    assert result.periods == ()
    # Начальный остаток года (1000) не выдаётся за остаток на начало мая (D58).
    assert result.opening_balance is None
    assert result.closing_balance is None
    assert result.opening_balance_confirmed is False


# --- Динамика ----------------------------------------------------------------------------


def test_monthly_dynamics(conn: Connection, synthetic_year: SyntheticYear) -> None:
    result = dynamics.calculate_dynamics(conn, year=YEAR)

    actual = {
        month_label(item.period_id): {
            "status": item.status,
            "preliminary": item.preliminary,
            "fact": (item.income_fact, item.expenses_fact, item.net_cashflow_fact),
            "plan": (item.income_plan, item.expenses_plan, item.net_cashflow_plan),
            "closing": item.closing_balance_fact,
        }
        for item in result.periods
    }
    assert actual == {
        label: {
            "status": row["status"],
            "preliminary": row["preliminary"],
            "fact": expected(row["fact"]),
            "plan": expected(row["plan"]),
            "closing": oracle.dec(row["closing"]),
        }
        for label, row in oracle.DYNAMICS.items()
    }


# --- Структуры и Top-N -------------------------------------------------------------------


def structure_rows(structure: Structure) -> tuple[object, ...]:
    return (
        structure.total,
        tuple((item.code, item.amount, item.share_pct) for item in structure.items),
    )


def expected_structure(values: tuple[str, tuple[tuple[str, str, str], ...]]) -> tuple[object, ...]:
    total, items = values
    return (
        oracle.dec(total),
        tuple((code, oracle.dec(amount), oracle.dec(share)) for code, amount, share in items),
    )


def test_structures(conn: Connection, synthetic_year: SyntheticYear) -> None:
    result = structures.calculate_structures(conn, year=YEAR)

    assert structure_rows(result[structures.STRUCTURE_EXPENSES]) == expected_structure(
        oracle.STRUCTURE_EXPENSES
    )
    assert structure_rows(result[structures.STRUCTURE_INCOME]) == expected_structure(
        oracle.STRUCTURE_INCOME
    )
    assert structure_rows(result[structures.STRUCTURE_PROJECT]) == expected_structure(
        oracle.STRUCTURE_PROJECT
    )


def test_top_expenses(conn: Connection, synthetic_year: SyntheticYear) -> None:
    result = top_expenses.calculate_top_expenses(conn, year=YEAR)

    assert tuple(
        (item.rank, item.group_code, item.category_code, item.amount, item.share_pct)
        for item in result.items
    ) == tuple(
        (rank, group, category, oracle.dec(amount), oracle.dec(share))
        for rank, group, category, amount, share in oracle.TOP_EXPENSES
    )
    assert result.total_expenses == oracle.dec(oracle.TOP_TOTAL_EXPENSES)
    assert result.excluded_zero == oracle.TOP_EXCLUDED_ZERO
    assert result.negative_included == oracle.TOP_NEGATIVE_INCLUDED


def test_top_expenses_limit_keeps_order(conn: Connection, synthetic_year: SyntheticYear) -> None:
    result = top_expenses.calculate_top_expenses(conn, year=YEAR, limit=3)

    assert [item.category_code for item in result.items] == [
        category for _, _, category, _, _ in oracle.TOP_EXPENSES[:3]
    ]


# --- E. Численность -----------------------------------------------------------------------


def test_headcount_by_month(conn: Connection, synthetic_year: SyntheticYear) -> None:
    result = headcount.calculate_headcount(conn, year=YEAR)

    actual = {
        month_label(period.period_id): {
            group.code: (group.plan, group.fact, group.variance_count, group.variance_pct)
            for group in period.groups
        }
        for period in result.periods
    }
    assert actual == {
        label: {
            code: (
                None if plan is None else Decimal(plan),
                None if fact is None else Decimal(fact),
                None if variance is None else Decimal(variance),
                oracle.dec(pct),
            )
            for code, (plan, fact, variance, pct) in groups.items()
        }
        for label, groups in oracle.HEADCOUNT.items()
    }
    assert [month_label(period.period_id) for period in result.periods] == list(oracle.MONTHS)
    assert {month_label(period.period_id): period.status for period in result.periods} == (
        oracle.STATUSES
    )


def test_headcount_averages(conn: Connection, synthetic_year: SyntheticYear) -> None:
    ytd = headcount.calculate_headcount(conn, year=YEAR)

    assert ytd.average_actual == {
        code: oracle.dec(value) for code, value in oracle.HEADCOUNT_AVERAGES.items()
    }
    assert tuple(month_label(p) for p in ytd.average_periods) == oracle.HEADCOUNT_AVERAGE_PERIODS


def test_headcount_average_in_month_mode_uses_closed_chain(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    """Регресс 5A: в режиме месяца среднее равнялось значению одного месяца."""
    for month in (1, 4, 5):
        result = headcount.calculate_headcount(conn, year=YEAR, month=month)

        assert tuple(month_label(p) for p in result.average_periods) == (
            oracle.HEADCOUNT_AVERAGE_PERIODS
        )
        assert result.average_actual == {
            code: oracle.dec(value) for code, value in oracle.HEADCOUNT_AVERAGES.items()
        }, month


# --- G. Лимиты -----------------------------------------------------------------------------


def test_validated_limits_are_unavailable(conn: Connection, synthetic_year: SyntheticYear) -> None:
    availability = limits.calculate_limits(conn, year=YEAR)
    summary = finance.calculate_finance_summary(conn, year=YEAR)

    assert availability.available is False
    assert availability.reason == oracle.LIMITS_REASON
    assert summary.metadata.limits_available is False
    assert summary.metadata.limits_reason == oracle.LIMITS_REASON


# --- Оркестратор ---------------------------------------------------------------------------


def test_dashboard_equals_individual_calculations(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    for month in (None, 2, 4, 5):
        result = calculate_dashboard(conn, year=YEAR, month=month)

        assert result.finance == finance.calculate_finance_summary(conn, year=YEAR, month=month)
        assert result.plan_fact == plan_fact.calculate_plan_fact(conn, year=YEAR, month=month)
        assert result.cashflow == cashflow.calculate_cashflow(conn, year=YEAR, month=month)
        assert result.structures == structures.calculate_structures(conn, year=YEAR, month=month)
        assert result.top_expenses == top_expenses.calculate_top_expenses(
            conn, year=YEAR, month=month
        )
        assert result.dynamics == dynamics.calculate_dynamics(conn, year=YEAR)
        assert result.headcount == headcount.calculate_headcount(conn, year=YEAR, month=month)
        assert result.limits == limits.calculate_limits(conn, year=YEAR)


def test_metadata_is_consistent_across_calculations(
    conn: Connection, synthetic_year: SyntheticYear
) -> None:
    result = calculate_dashboard(conn, year=YEAR)
    sections = (
        result.finance.metadata,
        result.plan_fact.metadata,
        result.cashflow.metadata,
        result.top_expenses.metadata,
        result.dynamics.metadata,
        result.headcount.metadata,
    )

    assert len(set(sections)) == 1
    meta = sections[0]
    assert meta.opening_balance_confirmed is False
    assert meta.plan_version_code == oracle.PLAN_VERSION_CODE
    assert month_label(meta.last_closed_period) == oracle.LAST_CLOSED
