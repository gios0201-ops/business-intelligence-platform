# Modified for the Nova BI demo edition. See NOTICE.
"""Правила лимитов и ГГЭ (фаза 2.3C, D118–D123): чистые функции, без БД."""

from datetime import date
from decimal import Decimal

import pytest

from app.services.calculations import limit_rules as rules
from app.services.calculations.dto import LimitMeasures
from app.services.calculations.queries import LimitMappingRef

YEAR = 2027
PERIODS = tuple(YEAR * 100 + month for month in range(1, 13))
JANUARY, FEBRUARY, MARCH, APRIL, MAY, JUNE = PERIODS[:6]
ARTICLE, OTHER_ARTICLE = 1, 2
CATEGORY, SECOND_CATEGORY = 10, 11
NTH, CTR = 1, 2


def rule(
    *,
    article: int = ARTICLE,
    category: int = CATEGORY,
    share: str = "1",
    site: int | None = None,
    valid_from: date = date(2026, 1, 1),
    valid_to: date | None = None,
) -> LimitMappingRef:
    return LimitMappingRef(
        limit_article_id=article,
        category_id=category,
        category_code=f"C{category}",
        category_name=f"Категория {category}",
        category_sort_order=category,
        site_id=site,
        site_code=None,
        share=Decimal(share),
        valid_from=valid_from,
        valid_to=valid_to,
    )


def measures(
    *,
    current: str | None = "0",
    historical: str | None = "0",
    budget: str | None = "100",
    has_input: bool = True,
    in_input: bool = True,
    has_mapping: bool = True,
    periods: tuple[int, ...] = (JANUARY,),
) -> LimitMeasures:
    months = {JANUARY: {CATEGORY: Decimal(current)}} if current is not None else {}
    return rules.article_measures(
        periods=periods if current is not None else (),
        window=PERIODS,
        months=months,
        has_input=has_input,
        in_input=in_input,
        has_mapping=has_mapping,
        historical_actual=None if historical is None else Decimal(historical),
        budget=None if budget is None else Decimal(budget),
    )


# --- граница исторического факта (D120) -------------------------------------------------


@pytest.mark.parametrize(
    ("historical_date", "first_month"),
    [
        # «Факт на 01.01» — граница на начало января: январь добавляется (без сдвига на месяц).
        (date(2027, 1, 1), JANUARY),
        (date(2026, 12, 31), JANUARY),
        (date(2025, 6, 30), JANUARY),
        # Дата внутри января: январь частично покрыт историей и не добавляется.
        (date(2027, 1, 2), FEBRUARY),
        (date(2027, 3, 31), APRIL),
        (date(2027, 4, 1), APRIL),
        (date(2027, 4, 2), MAY),
        (None, JANUARY),
    ],
)
def test_fact_window_starts_at_first_month_not_before_historical_date(
    historical_date: date | None, first_month: int
) -> None:
    window = rules.fact_window(PERIODS, historical_date)

    assert window[0] == first_month
    assert window == tuple(period for period in PERIODS if period >= first_month)


def test_fact_window_is_empty_when_history_covers_the_whole_year() -> None:
    assert rules.fact_window(PERIODS, date(2028, 1, 2)) == ()


@pytest.mark.parametrize(
    ("historical", "historical_date", "flags"),
    [
        ("10", date(2027, 1, 1), ()),
        ("10", date(2027, 3, 31), ()),
        ("10", date(2027, 3, 15), (rules.FLAG_HISTORICAL_DATE_NOT_MONTH_BOUNDARY,)),
        ("10", None, (rules.FLAG_HISTORICAL_DATE_MISSING,)),
        (None, None, ()),
    ],
)
def test_historical_date_flags(
    historical: str | None, historical_date: date | None, flags: tuple[str, ...]
) -> None:
    value = None if historical is None else Decimal(historical)
    assert rules.historical_date_flags(value, historical_date) == flags


# --- маппинг (D119) ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("valid_from", "valid_to", "applies_in_march"),
    [
        (date(2027, 3, 1), None, True),  # начало включительно
        (date(2027, 3, 2), None, False),  # правило со 2-го числа — с апреля
        (date(2026, 1, 1), date(2027, 3, 1), True),  # конец включительно
        (date(2026, 1, 1), date(2027, 2, 28), False),
    ],
)
def test_mapping_validity_is_checked_on_the_first_day_inclusive(
    valid_from: date, valid_to: date | None, applies_in_march: bool
) -> None:
    assert rules.rule_valid_in(rule(valid_from=valid_from, valid_to=valid_to), MARCH) is (
        applies_in_march
    )


def test_mapping_site_restricts_rows_and_null_site_takes_all() -> None:
    assert rules.rule_applies(rule(site=CTR), MARCH, CTR)
    assert not rules.rule_applies(rule(site=CTR), MARCH, NTH)
    assert rules.rule_applies(rule(site=None), MARCH, NTH)
    assert rules.rule_applies(rule(site=None), MARCH, None)


def test_contributions_apply_share_site_validity_and_several_categories() -> None:
    facts = {
        (JANUARY, CATEGORY, NTH): Decimal("100.00"),
        (JANUARY, SECOND_CATEGORY, NTH): Decimal("40.00"),
        (FEBRUARY, CATEGORY, CTR): Decimal("10.00"),
        (APRIL, CATEGORY, NTH): Decimal("7.00"),
        (JANUARY, 99, NTH): Decimal("999.00"),  # категория без правила
    }
    mapping = [
        rule(share="0.25", valid_to=date(2027, 3, 31)),
        rule(category=SECOND_CATEGORY, site=NTH),
        rule(article=OTHER_ARTICLE, share="0.75", valid_to=date(2027, 3, 31)),
    ]

    result = rules.mapped_contributions(facts, mapping)

    assert result[ARTICLE] == {
        JANUARY: {CATEGORY: Decimal("25.0000000"), SECOND_CATEGORY: Decimal("40.00")},
        FEBRUARY: {CATEGORY: Decimal("2.5000000")},
    }
    # Та же категория делится между статьями долями; апрель вне срока обоих правил.
    assert result[OTHER_ARTICLE] == {
        JANUARY: {CATEGORY: Decimal("75.0000000")},
        FEBRUARY: {CATEGORY: Decimal("7.5000000")},
    }


def test_has_mapping_in_year() -> None:
    assert rules.has_mapping_in([rule()], PERIODS)
    assert not rules.has_mapping_in([rule(valid_to=date(2026, 12, 31))], PERIODS)
    assert not rules.has_mapping_in([], PERIODS)


# --- факт набора месяцев -----------------------------------------------------------------


def test_current_actual_is_null_without_periods_and_zero_without_rows() -> None:
    months = {JANUARY: {CATEGORY: Decimal("5")}}

    assert rules.current_actual(months, (), PERIODS) == (None, ())
    # Месяцы есть, строк нет — настоящий ноль.
    assert rules.current_actual({}, (JANUARY, FEBRUARY), PERIODS) == (
        Decimal("0.00"),
        (JANUARY, FEBRUARY),
    )
    # Месяцы набора вне окна не складываются, но набор не пуст — ноль, а не «нет данных».
    assert rules.current_actual(months, (JANUARY,), PERIODS[1:]) == (Decimal("0.00"), ())


def test_current_actual_rounds_share_fractions_to_kopecks() -> None:
    months = {JANUARY: {CATEGORY: Decimal("0.005")}, FEBRUARY: {CATEGORY: Decimal("0.004")}}

    total, used = rules.current_actual(months, (JANUARY, FEBRUARY), PERIODS)

    assert (total, used) == (Decimal("0.01"), (JANUARY, FEBRUARY))


# --- статья (D121) ------------------------------------------------------------------------


def test_within_limit_compares_accumulated_with_budget() -> None:
    result = measures(current="30", historical="40", budget="100")

    assert (result.accumulated, result.remaining) == (Decimal("70"), Decimal("30"))
    assert (result.utilization_pct, result.remaining_pct) == (Decimal("70.00"), Decimal("30.00"))
    assert result.status == "WITHIN_LIMIT" and result.status_reason is None
    # В лимите превышение — 0,00 %, а не «нет данных».
    assert result.exceedance_pct == Decimal("0.00")
    assert result.warning is False


def test_exceeded_limit() -> None:
    result = measures(current="60", historical="65", budget="100")

    assert result.status == "EXCEEDED"
    assert result.remaining == Decimal("-25")
    assert (result.utilization_pct, result.exceedance_pct) == (Decimal("125.00"), Decimal("25.00"))
    assert result.warning is True


def test_accumulated_equal_to_budget_is_within_limit() -> None:
    result = measures(current="50", historical="50", budget="100")

    assert (result.status, result.exceedance_pct) == ("WITHIN_LIMIT", Decimal("0.00"))
    assert result.remaining_pct == Decimal("0.00") and result.warning is True


@pytest.mark.parametrize(
    ("current", "remaining_pct", "warning"),
    [("90", "10.00", False), ("90.01", "9.99", True), ("89.99", "10.01", False)],
)
def test_remaining_warning_boundary_is_strictly_below_ten_percent(
    current: str, remaining_pct: str, warning: bool
) -> None:
    result = measures(current=current, historical="0", budget="100")

    assert (result.remaining_pct, result.warning) == (Decimal(remaining_pct), warning)
    assert result.status == "WITHIN_LIMIT"


def test_negative_actual_is_kept_as_is() -> None:
    result = measures(current="-30", historical="10", budget="100")

    assert result.accumulated == Decimal("-20")
    assert (result.utilization_pct, result.remaining_pct) == (Decimal("-20.00"), Decimal("120.00"))
    assert (result.status, result.warning) == ("WITHIN_LIMIT", False)


def test_null_budget_gives_no_data_without_percentages() -> None:
    result = measures(current="30", historical="40", budget=None)

    assert (result.status, result.status_reason) == ("NO_DATA", "NO_BUDGET")
    assert result.accumulated == Decimal("70")
    assert result.remaining is None
    assert (result.utilization_pct, result.remaining_pct, result.exceedance_pct) == (
        None,
        None,
        None,
    )
    assert result.warning is None


def test_zero_budget_gives_no_data_but_keeps_rub_remaining() -> None:
    result = measures(current="30", historical="40", budget="0")

    assert (result.status, result.status_reason) == ("NO_DATA", "ZERO_BUDGET")
    assert result.remaining == Decimal("-70")
    assert (result.utilization_pct, result.remaining_pct, result.exceedance_pct) == (
        None,
        None,
        None,
    )


def test_zero_actual_is_a_valid_value() -> None:
    result = measures(current="0", historical="0", budget="100")

    assert result.current_actual == Decimal("0.00")
    assert (result.accumulated, result.status) == (Decimal("0.00"), "WITHIN_LIMIT")


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        (
            {"has_input": False, "in_input": False, "historical": None, "budget": None},
            "NO_LIMITS_INPUT",
        ),
        ({"in_input": False, "historical": None, "budget": None}, "NOT_IN_LIMITS_INPUT"),
        ({"has_mapping": False}, "NO_CONFIRMED_MAPPING"),
        ({"current": None}, "NO_FACT_PERIODS"),
        ({"historical": None}, "NO_HISTORICAL_ACTUAL"),
    ],
)
def test_no_data_reasons(kwargs: dict[str, object], reason: str) -> None:
    result = measures(**kwargs)  # type: ignore[arg-type]

    assert (result.status, result.status_reason) == ("NO_DATA", reason)
    assert result.utilization_pct is None and result.warning is None


def test_article_without_mapping_has_no_current_actual() -> None:
    result = measures(current="5", has_mapping=False)

    assert (result.current_actual, result.accumulated, result.periods) == (None, None, ())


# --- группа ГГЭ (D116, D122) ----------------------------------------------------------------


def member(
    code: str, accumulated: str | None, current: str | None = "0"
) -> tuple[str, LimitMeasures]:
    measures_ = LimitMeasures(
        current_actual=None if current is None else Decimal(current),
        accumulated=None if accumulated is None else Decimal(accumulated),
        remaining=None,
        remaining_pct=None,
        utilization_pct=None,
        exceedance_pct=None,
        status="NO_DATA",
        status_reason="NO_BUDGET",
        warning=None,
        periods=(),
    )
    return code, measures_


def test_gge_group_sums_member_accumulated_against_final_limit() -> None:
    result = rules.gge_measures(
        has_input=True,
        limit=Decimal("200"),
        members=[member("A", "150", "50"), member("B", "90", "40")],
    )

    assert (result.current_actual, result.accumulated) == (Decimal("90"), Decimal("240"))
    assert result.remaining == Decimal("-40")
    assert (result.utilization_pct, result.exceedance_pct) == (Decimal("120.00"), Decimal("20.00"))
    assert (result.status, result.missing_members) == ("EXCEEDED", ())


def test_gge_group_within_limit_has_zero_exceedance() -> None:
    result = rules.gge_measures(has_input=True, limit=Decimal("200"), members=[member("A", "100")])

    assert (result.status, result.exceedance_pct, result.utilization_pct) == (
        "WITHIN_LIMIT",
        Decimal("0.00"),
        Decimal("50.00"),
    )


def test_gge_group_is_no_data_when_a_member_has_no_data() -> None:
    result = rules.gge_measures(
        has_input=True,
        limit=Decimal("200"),
        members=[member("A", "100"), member("B", None), member("C", "5")],
    )

    assert (result.status, result.status_reason) == ("NO_DATA", "MEMBER_NO_DATA")
    assert result.missing_members == ("B",)
    assert (result.accumulated, result.remaining, result.utilization_pct) == (None, None, None)


def test_gge_member_zero_does_not_make_group_no_data() -> None:
    result = rules.gge_measures(
        has_input=True, limit=Decimal("200"), members=[member("A", "0"), member("B", "50")]
    )

    assert (result.status, result.accumulated) == ("WITHIN_LIMIT", Decimal("50"))


@pytest.mark.parametrize(
    ("has_input", "limit", "members", "reason"),
    [
        (False, None, [("A", "1")], "NO_LIMITS_INPUT"),
        (True, None, [("A", "1")], "NO_GGE_LIMIT"),
        (True, "100", [], "EMPTY_GROUP"),
    ],
)
def test_gge_no_data_reasons(
    has_input: bool, limit: str | None, members: list[tuple[str, str]], reason: str
) -> None:
    result = rules.gge_measures(
        has_input=has_input,
        limit=None if limit is None else Decimal(limit),
        members=[member(code, value) for code, value in members],
    )

    assert (result.status, result.status_reason) == ("NO_DATA", reason)
