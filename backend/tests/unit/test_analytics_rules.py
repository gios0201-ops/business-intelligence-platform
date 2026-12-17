"""Правила аналитики без БД: направление, сравнение, выборка, квартал, пороги уведомлений.

Проверяется то, что можно проверить арифметикой: деление на ноль не превращается в число,
`NULL` не становится нулём, отрицательный план делится по прежнему правилу (D59 не меняли),
а уровни уведомлений остаются нейтральными.
"""

from decimal import Decimal

import pytest

from app.services.calculations.drivers import KIND_COMPARISON, KIND_VARIANCE, rankings_of
from app.services.calculations.dto import (
    SEVERITY_ATTENTION,
    SEVERITY_INFO,
    CalculationMetadata,
    ComparisonMetric,
    DataQuality,
    DriverItem,
    Drivers,
    DriverSet,
    FinanceSummary,
    Metrics,
    PeriodComparison,
    PeriodRef,
    direction,
)
from app.services.calculations.errors import DimensionNotAvailableError
from app.services.calculations.insights import (
    ATTENTION_COMPARISON_PCT,
    ATTENTION_VARIANCE_PCT,
    CODE_LARGE_COMPARISON_CHANGE,
    CODE_LARGE_PLAN_VARIANCE,
    CODE_NO_FACT,
    CODE_PRELIMINARY,
    MAX_INSIGHTS,
    alerts_of,
    insights_of,
)
from app.services.calculations.period_context import (
    MODE_QUARTER,
    period_context_from_statuses,
    quarter_months,
    quarter_of,
    quarter_periods,
)
from app.services.calculations.queries import CategoryRef, GroupRef
from app.services.calculations.selection import build_selection

CLOSED = "CLOSED"
OPEN = "OPEN"

GROUPS = (
    GroupRef(id=1, code="INCOME", name="Доход", kind="income", sort_order=1),
    GroupRef(id=2, code="PAYROLL", name="ФОТ", kind="expense", sort_order=2),
)
CATEGORIES = (
    CategoryRef(id=10, code="ADV", name="Аванс", group_id=1, sort_order=1, is_active=True),
    CategoryRef(id=20, code="SALARY", name="Оклад", group_id=2, sort_order=1, is_active=True),
    CategoryRef(id=21, code="TAX", name="Взносы", group_id=2, sort_order=2, is_active=True),
)


# --- направление и сравнение ------------------------------------------------------------


def test_direction_is_neutral_and_none_for_missing_delta() -> None:
    assert direction(Decimal("1")) == "UP"
    assert direction(Decimal("-1")) == "DOWN"
    assert direction(Decimal("0")) == "FLAT"
    assert direction(None) is None


def test_comparison_metric_computes_delta_and_percent() -> None:
    metric = ComparisonMetric.of(
        key="expenses",
        name="Расходы",
        kind="expense",
        current=Decimal("520"),
        previous=Decimal("650"),
    )

    assert (metric.delta, metric.delta_pct, metric.direction) == (
        Decimal("-130"),
        Decimal("-20.00"),
        "DOWN",
    )


def test_comparison_metric_keeps_null_when_a_period_has_no_fact() -> None:
    metric = ComparisonMetric.of(
        key="income", name="Доходы", kind="income", current=None, previous=Decimal("100")
    )

    assert (metric.delta, metric.delta_pct, metric.direction) == (None, None, None)


def test_comparison_percent_follows_d59_for_zero_and_negative_base() -> None:
    def metric(current: str, previous: str) -> ComparisonMetric:
        return ComparisonMetric.of(
            key="net_cashflow",
            name="Результат",
            kind=None,
            current=Decimal(current),
            previous=Decimal(previous),
        )

    zero_base = metric("5", "0")
    both_negative = metric("-210", "-230")
    sign_change = metric("889", "-4")

    assert (zero_base.delta, zero_base.delta_pct) == (Decimal("5"), None)
    assert zero_base.delta_pct_reason == "ZERO_BASE"
    # Обе величины отрицательные: изменение делится на модуль базы, знак процента совпадает с
    # направлением изменения в рублях: (−210 − (−230)) / 230 = +8,70 %.
    assert both_negative.delta_pct == Decimal("8.70")
    assert both_negative.direction == "UP"
    assert both_negative.delta_pct_reason is None
    # Смена знака: изменение в рублях есть, процента нет (раньше было бы −22 325 %).
    assert (sign_change.delta, sign_change.delta_pct) == (Decimal("893"), None)
    assert sign_change.delta_pct_reason == "SIGN_MISMATCH"


# --- квартал ------------------------------------------------------------------------------


def test_quarter_helpers_follow_calendar_formula() -> None:
    assert quarter_months(1) == (1, 2, 3)
    assert quarter_months(4) == (10, 11, 12)
    assert quarter_periods(2025, 3) == (202507, 202508, 202509)
    assert [quarter_of(month) for month in (1, 3, 4, 12)] == [1, 1, 2, 4]
    with pytest.raises(ValueError):
        quarter_months(5)


def test_quarter_context_takes_fact_only_from_periods_with_data() -> None:
    statuses = {202501: CLOSED, 202502: CLOSED, 202503: OPEN}
    period = period_context_from_statuses(year=2025, statuses=statuses, quarter=1)

    assert period.mode == MODE_QUARTER
    assert period.requested_periods == (202501, 202502, 202503)
    # План есть у всех трёх месяцев, факт — только там, где период не NO_DATA.
    assert period.plan_periods == (202501, 202502, 202503)
    assert period.fact_periods == (202501, 202502, 202503)
    assert period.is_preliminary is True
    assert period.has_fact is True


def test_quarter_without_any_fact_has_no_fact_periods() -> None:
    period = period_context_from_statuses(year=2025, statuses={202501: CLOSED}, quarter=4)

    assert period.fact_periods == ()
    assert period.has_fact is False
    assert period.is_preliminary is False
    # NO_DATA не участвует в факте, но план квартала считается по всем трём месяцам.
    assert period.plan_periods == (202510, 202511, 202512)


def test_month_and_quarter_together_are_rejected() -> None:
    with pytest.raises(ValueError):
        period_context_from_statuses(year=2025, statuses={}, month=1, quarter=1)


# --- выборка (фильтры) ---------------------------------------------------------------------


def test_selection_without_filter_keeps_whole_reference() -> None:
    selection = build_selection(groups=GROUPS, categories=CATEGORIES)

    assert selection.is_filtered is False
    assert len(selection.groups) == 2
    assert len(selection.categories) == 3


def test_group_filter_keeps_only_its_categories() -> None:
    selection = build_selection(groups=GROUPS, categories=CATEGORIES, group_code="PAYROLL")

    assert selection.is_filtered is True
    assert [group.code for group in selection.groups] == ["PAYROLL"]
    assert [category.code for category in selection.categories] == ["SALARY", "TAX"]
    assert selection.income_groups == ()


def test_category_filter_implies_its_group_from_the_reference() -> None:
    selection = build_selection(groups=GROUPS, categories=CATEGORIES, category_code="TAX")

    assert selection.group_code == "PAYROLL"
    assert [category.code for category in selection.categories] == ["TAX"]


def test_unknown_or_conflicting_filter_is_rejected() -> None:
    with pytest.raises(DimensionNotAvailableError):
        build_selection(groups=GROUPS, categories=CATEGORIES, group_code="NOPE")
    with pytest.raises(DimensionNotAvailableError):
        build_selection(groups=GROUPS, categories=CATEGORIES, category_code="NOPE")
    with pytest.raises(DimensionNotAvailableError):
        build_selection(
            groups=GROUPS, categories=CATEGORIES, group_code="INCOME", category_code="TAX"
        )


# --- сортировки -----------------------------------------------------------------------------


def driver(code: str, contribution: str, *, kind: str = "expense") -> DriverItem:
    return DriverItem(
        group_code="PAYROLL",
        group_name="ФОТ",
        kind=kind,
        level="CATEGORY",
        contribution=Decimal(contribution),
        share_pct=None,
        base=Decimal("0"),
        current=Decimal(contribution),
        category_code=code,
        category_name=code,
    )


def test_rankings_split_growth_and_decline_and_keep_negatives() -> None:
    comparison = DriverSet(
        kind=KIND_COMPARISON,
        available=True,
        total=Decimal("0"),
        attributed=Decimal("0"),
        unattributed=Decimal("0"),
        items=(driver("A", "50"), driver("B", "-70"), driver("C", "10")),
    )
    variance = DriverSet(
        kind=KIND_VARIANCE,
        available=True,
        total=Decimal("-10"),
        attributed=Decimal("-10"),
        unattributed=Decimal("0"),
        items=(driver("B", "-70"), driver("A", "50")),
    )

    rankings = rankings_of(Drivers(variance=variance, comparison=comparison), limit=2)

    assert [item.category_code for item in rankings.variance] == ["B", "A"]
    assert [item.category_code for item in rankings.growth] == ["A", "C"]
    # Отрицательные значения не отбрасываются молча (DQ-13).
    assert [item.category_code for item in rankings.decline] == ["B"]


def test_rankings_are_empty_when_a_driver_set_is_unavailable() -> None:
    rankings = rankings_of(
        Drivers(
            variance=DriverSet(kind=KIND_VARIANCE, available=False, reason="NO_FACT_IN_PERIOD"),
            comparison=DriverSet(kind=KIND_COMPARISON, available=False, reason="NO_FACT_IN_PERIOD"),
        )
    )

    assert (rankings.variance, rankings.growth, rankings.decline) == ((), (), ())


# --- утверждения и уведомления ---------------------------------------------------------------


def metadata(**kwargs: object) -> CalculationMetadata:
    values: dict[str, object] = {
        "year": 2025,
        "period_id": 202504,
        "period_status": OPEN,
        "preliminary": True,
        "last_closed_period": 202503,
        "fact_through_period": 202503,
        "opening_balance_confirmed": False,
        "limits_available": False,
        "mode": "MONTH",
    }
    values.update(kwargs)
    return CalculationMetadata(**values)  # type: ignore[arg-type]


def finance(expenses: Metrics, income: Metrics, **kwargs: object) -> FinanceSummary:
    return FinanceSummary(
        metadata=metadata(**kwargs),
        groups=(),
        total_income=income,
        total_expenses=expenses,
        net_cashflow=Metrics.of(income.fact, income.plan),
    )


def empty_drivers() -> Drivers:
    return Drivers(
        variance=DriverSet(kind=KIND_VARIANCE, available=False, reason="NO_FACT_IN_PERIOD"),
        comparison=DriverSet(kind=KIND_COMPARISON, available=False, reason="NO_FACT_IN_PERIOD"),
    )


def unavailable_comparison(reason: str = "NO_PREVIOUS_PERIOD_IN_YEAR") -> PeriodComparison:
    return PeriodComparison(
        available=False,
        reason=reason,
        current=PeriodRef(mode="MONTH", periods=(202504,), period_id=202504),
    )


def test_preliminary_and_missing_fact_are_stated_explicitly() -> None:
    statements = insights_of(
        finance=finance(Metrics(), Metrics()),
        comparison=unavailable_comparison(),
        drivers=empty_drivers(),
        has_fact=False,
        preliminary=True,
    )

    codes = [item.code for item in statements]
    assert codes[:2] == [CODE_NO_FACT, CODE_PRELIMINARY]
    assert all(item.severity == SEVERITY_INFO for item in statements)


def test_insights_are_capped_and_carry_machine_values_only() -> None:
    statements = insights_of(
        finance=finance(
            Metrics.of(Decimal("520"), Decimal("700")),
            Metrics.of(Decimal("1000"), Decimal("900")),
        ),
        comparison=unavailable_comparison(),
        drivers=empty_drivers(),
        has_fact=True,
        preliminary=True,
    )

    assert len(statements) <= MAX_INSIGHTS
    variance = next(item for item in statements if item.code == "PLAN_VARIANCE")
    # Значения — строки контракта, а не отформатированный текст: фразу собирает клиент.
    assert variance.values["amount"] == "-180.00"
    assert variance.values["pct"] == "-25.71"
    assert variance.values["direction"] == "DOWN"


def test_alerts_use_neutral_severity_above_technical_threshold() -> None:
    alerts = alerts_of(
        finance=finance(
            Metrics.of(Decimal("520"), Decimal("700")),  # −25.71 % → выше порога
            Metrics.of(Decimal("101"), Decimal("100")),  # +1.00 % → ниже порога
        ),
        comparison=unavailable_comparison(),
        quality=DataQuality(
            plan_version_code="SYNTH",
            opening_balance_confirmed=False,
            last_applied_at=None,
            last_applied_dataset=None,
        ),
        has_fact=True,
        preliminary=False,
    )

    codes = [(item.code, item.severity) for item in alerts]
    assert (CODE_LARGE_PLAN_VARIANCE, SEVERITY_ATTENTION) in codes
    assert sum(1 for code, _severity in codes if code == CODE_LARGE_PLAN_VARIANCE) == 1
    assert ("OPENING_BALANCE_UNCONFIRMED", SEVERITY_INFO) in codes
    assert all(severity in (SEVERITY_INFO, SEVERITY_ATTENTION) for _code, severity in codes)


def test_comparison_alert_fires_only_above_its_own_threshold() -> None:
    comparison = PeriodComparison(
        available=True,
        reason=None,
        current=PeriodRef(mode="MONTH", periods=(202502,), period_id=202502),
        previous=PeriodRef(mode="MONTH", periods=(202501,), period_id=202501),
        totals=(
            ComparisonMetric.of(
                key="expenses",
                name="Расходы",
                kind="expense",
                current=Decimal("520"),
                previous=Decimal("650"),
            ),
            ComparisonMetric.of(
                key="income",
                name="Доходы",
                kind="income",
                current=Decimal("1010"),
                previous=Decimal("1000"),
            ),
        ),
    )

    alerts = alerts_of(
        finance=finance(Metrics(), Metrics()),
        comparison=comparison,
        quality=DataQuality(
            plan_version_code=None,
            opening_balance_confirmed=True,
            last_applied_at=None,
            last_applied_dataset=None,
        ),
        has_fact=True,
        preliminary=False,
    )

    changes = [item for item in alerts if item.code == CODE_LARGE_COMPARISON_CHANGE]
    assert [item.values["metric"] for item in changes] == ["expenses"]
    assert changes[0].values["threshold_pct"] == f"{ATTENTION_COMPARISON_PCT:.2f}"
    assert ATTENTION_VARIANCE_PCT == Decimal("10")


# --- накопленный итог года (D46) ----------------------------------------------------------------


def test_ytd_periods_stop_at_the_end_of_the_selected_period() -> None:
    statuses = {202601 + index: CLOSED for index in range(8)} | {202609: OPEN}

    august = period_context_from_statuses(year=2026, statuses=statuses, month=8)
    september = period_context_from_statuses(year=2026, statuses=statuses, month=9)
    october = period_context_from_statuses(year=2026, statuses=statuses, month=10)
    third_quarter = period_context_from_statuses(year=2026, statuses=statuses, quarter=3)
    march = period_context_from_statuses(year=2026, statuses=statuses, month=3)

    january_august = tuple(range(202601, 202609))
    assert august.ytd_periods == january_august
    # Открытый сентябрь в итог не входит; NO_DATA-октябрь тоже.
    assert september.ytd_periods == january_august
    assert october.ytd_periods == january_august
    assert third_quarter.ytd_periods == january_august
    assert march.ytd_periods == (202601, 202602, 202603)


def test_gap_in_the_closed_chain_stops_ytd() -> None:
    # Февраль открыт: март снова закрыт, но перепрыгнуть через февраль нельзя.
    statuses = {202601: CLOSED, 202602: OPEN, 202603: CLOSED}

    march = period_context_from_statuses(year=2026, statuses=statuses, month=3)
    first_quarter = period_context_from_statuses(year=2026, statuses=statuses, quarter=1)

    assert march.ytd_periods == (202601,)
    assert first_quarter.ytd_periods == (202601,)


def test_ytd_is_empty_without_closed_months() -> None:
    period = period_context_from_statuses(year=2026, statuses={202601: OPEN}, month=1)

    assert period.ytd_periods == ()


def test_empty_ytd_serializes_to_nulls_not_zeros() -> None:
    from app.services.calculations import serialization
    from app.services.calculations.dto import YtdSummary

    payload = serialization.ytd(
        YtdSummary(
            periods=(),
            total_income=Metrics.of(None, None),
            total_expenses=Metrics.of(None, None),
            net_cashflow=Metrics.of(None, None),
        )
    )

    assert payload is not None
    assert (payload["period_from"], payload["period_to"], payload["periods"]) == (None, None, [])
    assert payload["totals"]["income"] == {
        "fact": None,
        "plan": None,
        "variance_amount": None,
        "variance_pct": None,
        "progress_pct": None,
        "pct_reason": None,
    }


def test_ytd_negative_plan_follows_d59_variant_d() -> None:
    from app.services.calculations import serialization
    from app.services.calculations.dto import YtdSummary

    # D59 (вариант D): план −100 и факт +50 разных знаков — процентов нет, рубли остаются.
    net = Metrics.of(Decimal("50"), Decimal("-100"))
    payload = serialization.ytd(
        YtdSummary(
            periods=(202601,),
            total_income=Metrics.of(None, None),
            total_expenses=Metrics.of(None, None),
            net_cashflow=net,
        )
    )

    assert payload is not None
    assert payload["totals"]["net_cashflow"] == {
        "fact": "50.00",
        "plan": "-100.00",
        "variance_amount": "150.00",
        "variance_pct": None,
        "progress_pct": None,
        "pct_reason": "SIGN_MISMATCH",
    }
