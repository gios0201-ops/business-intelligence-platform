# Modified for the Nova BI demo edition. See NOTICE.
"""Расчёт лимитов и ГГЭ (фаза 2.3C, D118–D123) на синтетических данных 2027 года.

Факт — активная версия `FIN_FACT`, входные значения — активная загрузка `LIMITS_INPUT` года;
всё создаётся в транзакции `conn` и откатывается после теста.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Connection, event

from app.services.calculations.context import build_calculation_context
from app.services.calculations.dto import GgeGroupResult, LimitArticleResult, LimitsReport
from app.services.calculations.errors import GgeGroupNotFoundError, LimitArticleNotFoundError
from app.services.calculations.limits import (
    article_detail_from_context,
    build_limits_context,
    calculate_limits,
    calculate_limits_report,
    gge_group_detail_from_context,
)
from tests.integration.calc_fixtures import NO_DATA, OPEN, create_batch
from tests.integration.helpers import execute, site_id
from tests.integration.limits_fixtures import (
    ARTICLE_CODES,
    GGE_CODES,
    YEAR,
    activate_limits,
    add_fact,
    add_limits_input,
    all_articles,
    month,
    set_mapping,
)

JAN, FEB, MAR, APR, MAY = (month(number) for number in range(1, 6))


def report(conn: Connection, year: int = YEAR) -> LimitsReport:
    return calculate_limits_report(conn, year=year)


def article(result: LimitsReport, code: str) -> LimitArticleResult:
    return next(item for item in result.articles if item.code == code)


def group(result: LimitsReport, code: str) -> GgeGroupResult:
    return next(item for item in result.gge_groups if item.code == code)


def rub(value: str) -> Decimal:
    return Decimal(value)


@contextmanager
def recorded_queries(conn: Connection) -> Iterator[list[str]]:
    statements: list[str] = []

    def listener(*args: Any) -> None:
        statements.append(args[2])

    event.listen(conn, "before_cursor_execute", listener)
    try:
        yield statements
    finally:
        event.remove(conn, "before_cursor_execute", listener)


# --- официальный и предварительный факт -----------------------------------------------------


def test_official_is_closed_chain_and_preliminary_adds_open_months(conn: Connection) -> None:
    add_fact(
        conn,
        {JAN: [("MATERIALS", 10)], FEB: [("MATERIALS", 20)], MAR: [("MATERIALS", 40)]},
        statuses={MAR: OPEN},
    )
    add_limits_input(conn, {"MATERIALS": {"budget": 1000, "historical": 100}})

    result = report(conn)
    materials = article(result, "MATERIALS")

    assert (materials.official.current_actual, materials.official.periods) == (
        rub("30.00"),
        (JAN, FEB),
    )
    assert (materials.preliminary.current_actual, materials.preliminary.periods) == (
        rub("70.00"),
        (JAN, FEB, MAR),
    )
    assert materials.official.accumulated == rub("130.00")
    assert materials.preliminary.accumulated == rub("170.00")
    assert (result.meta.official_actual_through, result.meta.preliminary_actual_through) == (
        FEB,
        MAR,
    )


def test_gap_stops_official_chain_and_later_closed_month_is_only_preliminary(
    conn: Connection,
) -> None:
    add_fact(
        conn,
        {
            JAN: [("MATERIALS", 1)],
            FEB: [("MATERIALS", 2)],
            MAR: [("MATERIALS", 4)],
            APR: [("MATERIALS", 8)],
        },
        statuses={FEB: OPEN, APR: NO_DATA},
    )
    add_limits_input(conn, {"MATERIALS": {"budget": 100}})

    result = report(conn)
    materials = article(result, "MATERIALS")

    assert result.meta.official_periods == (JAN,)
    assert result.meta.preliminary_periods == (JAN, FEB, MAR)
    assert materials.official.current_actual == rub("1.00")
    # Март закрыт после открытого февраля: только в предварительном; апрель NO_DATA — нигде.
    assert materials.preliminary.current_actual == rub("7.00")


def test_no_data_months_are_not_zero(conn: Connection) -> None:
    add_fact(conn, {JAN: [("MATERIALS", 5)]}, statuses={JAN: NO_DATA})
    add_limits_input(conn, {"MATERIALS": {"budget": 100}})

    materials = article(report(conn), "MATERIALS")

    for measures in (materials.official, materials.preliminary):
        assert measures.current_actual is None
        assert (measures.status, measures.status_reason) == ("NO_DATA", "NO_FACT_PERIODS")


def test_zero_actual_is_a_valid_value(conn: Connection) -> None:
    add_fact(conn, {JAN: [("SALARY", 5)]})
    add_limits_input(conn, {"MATERIALS": {"budget": 100, "historical": 0}})

    materials = article(report(conn), "MATERIALS")

    assert materials.official.current_actual == rub("0.00")
    assert (materials.official.accumulated, materials.official.status) == (
        rub("0.00"),
        "WITHIN_LIMIT",
    )


def test_without_limits_input_fact_is_still_calculated(conn: Connection) -> None:
    add_fact(conn, {JAN: [("MATERIALS", 5)]})

    result = report(conn)

    assert (result.meta.available, result.meta.reason) == (False, "NO_LIMITS_INPUT")
    assert result.meta.limits_as_of_date is None and result.meta.limits_input_batch_id is None
    assert [item.code for item in result.articles] == list(ARTICLE_CODES)
    assert [item.code for item in result.gge_groups] == list(GGE_CODES)
    materials = article(result, "MATERIALS")
    assert materials.official.current_actual == rub("5.00")
    assert (materials.budget, materials.official.accumulated) == (None, None)
    assert (materials.official.status, materials.official.status_reason) == (
        "NO_DATA",
        "NO_LIMITS_INPUT",
    )
    assert {item.official.status_reason for item in result.gge_groups} == {"NO_LIMITS_INPUT"}


# --- статусы статьи ---------------------------------------------------------------------------


def test_article_statuses_budget_edge_cases_and_warning_boundary(conn: Connection) -> None:
    add_fact(
        conn,
        {
            JAN: [
                ("SALARY", 5),
                ("SOCIAL_INS", 5),
                ("MATERIALS", 30),
                ("EQUIPMENT", 60),
                ("SUBCONTRACT_PIR", 90),
                ("SUBCONTRACT_SMR", "90.01"),
                ("CATERING", -30),
            ]
        },
    )
    add_limits_input(
        conn,
        {
            "SALARY_NTH": {"budget": None, "historical": 1},
            "SOCIAL_INS_NTH": {"budget": 0, "historical": 1},
            "MATERIALS": {"budget": 100, "historical": 40},
            "EQUIPMENT": {"budget": 100, "historical": 65},
            "SUBCONTRACT_PIR": {"budget": 100, "historical": 0},
            "SUBCONTRACT_SMR": {"budget": 100, "historical": 0},
            "CATERING": {"budget": 100, "historical": 10},
        },
    )

    result = report(conn)
    null_budget = article(result, "SALARY_NTH").official
    zero_budget = article(result, "SOCIAL_INS_NTH").official
    within = article(result, "MATERIALS").official
    exceeded = article(result, "EQUIPMENT").official
    exactly_ten = article(result, "SUBCONTRACT_PIR").official
    below_ten = article(result, "SUBCONTRACT_SMR").official
    negative = article(result, "CATERING").official

    assert (null_budget.status, null_budget.status_reason, null_budget.remaining) == (
        "NO_DATA",
        "NO_BUDGET",
        None,
    )
    assert null_budget.utilization_pct is None and null_budget.warning is None
    assert (zero_budget.status, zero_budget.status_reason) == ("NO_DATA", "ZERO_BUDGET")
    assert zero_budget.remaining == rub("-6.00")
    assert (zero_budget.utilization_pct, zero_budget.exceedance_pct) == (None, None)

    assert (within.status, within.utilization_pct, within.exceedance_pct) == (
        "WITHIN_LIMIT",
        rub("70.00"),
        rub("0.00"),
    )
    assert (within.remaining, within.remaining_pct, within.warning) == (
        rub("30.00"),
        rub("30.00"),
        False,
    )
    assert (exceeded.status, exceeded.utilization_pct, exceeded.exceedance_pct) == (
        "EXCEEDED",
        rub("125.00"),
        rub("25.00"),
    )
    assert exceeded.remaining == rub("-25.00") and exceeded.warning is True
    assert (exactly_ten.remaining_pct, exactly_ten.warning) == (rub("10.00"), False)
    assert (below_ten.remaining_pct, below_ten.warning, below_ten.status) == (
        rub("9.99"),
        True,
        "WITHIN_LIMIT",
    )
    assert (negative.current_actual, negative.accumulated, negative.utilization_pct) == (
        rub("-30.00"),
        rub("-20.00"),
        rub("-20.00"),
    )
    assert negative.status == "WITHIN_LIMIT"


def test_article_missing_from_input_is_no_data(conn: Connection) -> None:
    add_fact(conn, {JAN: [("MATERIALS", 5)]})
    add_limits_input(conn, {"EQUIPMENT": {"budget": 100}})

    materials = article(report(conn), "MATERIALS")

    assert materials.in_limits_input is False
    assert (materials.official.status, materials.official.status_reason) == (
        "NO_DATA",
        "NOT_IN_LIMITS_INPUT",
    )


# --- маппинг ------------------------------------------------------------------------------------


def test_multi_category_article_sums_its_categories(conn: Connection) -> None:
    add_fact(conn, {JAN: [("SPECIAL_MACHINERY", 10), ("SPARE_PARTS", 2), ("FUEL", 3)]})
    add_limits_input(conn, {"TRANSPORT_SERVICES": {"budget": 100}})

    context = build_limits_context(conn, year=YEAR)
    detail = article_detail_from_context(context, "TRANSPORT_SERVICES")

    assert detail.article.official.current_actual == rub("15.00")
    assert [rule.category_code for rule in detail.article.mapping] == [
        "SPECIAL_MACHINERY",
        "SPARE_PARTS",
        "FUEL",
    ]
    january = detail.months[0]
    assert [(item.category_code, item.amount) for item in january.categories] == [
        ("SPECIAL_MACHINERY", rub("10.00")),
        ("SPARE_PARTS", rub("2.00")),
        ("FUEL", rub("3.00")),
    ]


def test_mapping_share_is_applied(conn: Connection) -> None:
    set_mapping(conn, "SCAFFOLD_RENT", "SCAFFOLD_RENT", share=Decimal("0.5"))
    add_fact(conn, {JAN: [("SCAFFOLD_RENT", 40)]})
    add_limits_input(conn, {"SCAFFOLD_RENT": {"budget": 100}})

    assert article(report(conn), "SCAFFOLD_RENT").official.current_actual == rub("20.00")


def test_mapping_validity_bounds_are_inclusive_on_the_first_day_of_month(
    conn: Connection,
) -> None:
    set_mapping(conn, "MATERIALS", "MATERIALS", valid_from=date(YEAR, 3, 2))
    set_mapping(conn, "EQUIPMENT", "EQUIPMENT", valid_to=date(YEAR, 2, 1))
    rows = {period: [("MATERIALS", 1), ("EQUIPMENT", 10)] for period in (JAN, FEB, MAR, APR)}
    add_fact(conn, rows)
    add_limits_input(conn, {"MATERIALS": {"budget": 100}, "EQUIPMENT": {"budget": 100}})

    result = report(conn)

    # Правило со 2 марта действует с апреля; правило по 1 февраля — в январе и феврале.
    assert article(result, "MATERIALS").official.current_actual == rub("1.00")
    assert article(result, "EQUIPMENT").official.current_actual == rub("20.00")


def test_mapping_site_restricts_fact_rows(conn: Connection) -> None:
    set_mapping(conn, "TRANSPORT_SERVICES", "FUEL", site_id=site_id(conn, "CTR"))
    add_fact(conn, {JAN: [("FUEL", 3), ("FUEL", 4, "CTR"), ("SPARE_PARTS", 2, "CTR")]})
    add_limits_input(conn, {"TRANSPORT_SERVICES": {"budget": 100}})

    # Топливо — только Центр (4); запчасти без ограничения площадки (2).
    assert article(report(conn), "TRANSPORT_SERVICES").official.current_actual == rub("6.00")


def test_unconfirmed_mapping_is_not_used(conn: Connection) -> None:
    set_mapping(conn, "MATERIALS", "MATERIALS", is_confirmed=False, confirmed_at=None)
    add_fact(conn, {JAN: [("MATERIALS", 5)]})
    add_limits_input(conn, {"MATERIALS": {"budget": 100}})

    materials = article(report(conn), "MATERIALS")

    assert materials.mapping == ()
    assert (materials.official.current_actual, materials.official.status_reason) == (
        None,
        "NO_CONFIRMED_MAPPING",
    )


# --- исторический факт -----------------------------------------------------------------------


def test_historical_date_excludes_covered_months_without_double_count(conn: Connection) -> None:
    rows = {period: [("MATERIALS", 1), ("EQUIPMENT", 10)] for period in (JAN, FEB, MAR, APR)}
    add_fact(conn, rows)
    add_limits_input(
        conn,
        {
            "MATERIALS": {"budget": 100, "historical": 50, "historical_date": date(YEAR, 3, 31)},
            "EQUIPMENT": {"budget": 100, "historical": 50, "historical_date": date(YEAR, 1, 1)},
        },
    )

    context = build_limits_context(conn, year=YEAR)
    materials = article_detail_from_context(context, "MATERIALS")
    equipment = article(report(conn), "EQUIPMENT")

    # История по 31.03 включительно: добавляется только апрель.
    assert materials.article.official.current_actual == rub("1.00")
    assert materials.article.official.accumulated == rub("51.00")
    assert [item.in_window for item in materials.months[:4]] == [False, False, False, True]
    assert [item.in_official for item in materials.months[:4]] == [False, False, False, True]
    # «Факт на 01.01» — январь входит.
    assert equipment.official.current_actual == rub("40.00")
    assert equipment.flags == ()


# --- группы ГГЭ ------------------------------------------------------------------------------


def test_gge_membership_office_rent_in_overhead_and_articles_without_gge(
    conn: Connection,
) -> None:
    add_limits_input(conn, all_articles(budget=100), {code: {"limit": 100} for code in GGE_CODES})

    result = report(conn)

    assert "OFFICE_RENT" in group(result, "OVERHEAD").members
    for code in ("SUBCONTRACT_SMR", "SCAFFOLD_RENT"):
        assert article(result, code).gge_group_code is None
        assert all(code not in item.members for item in result.gge_groups)
    assert group(result, "MACHINE_OPERATION").members == ("TRANSPORT_SERVICES",)
    assert group(result, "DIRECT_LABOR_NTH").members == ("SALARY_NTH", "SOCIAL_INS_NTH")


def test_gge_group_is_no_data_when_a_member_has_no_data(conn: Connection) -> None:
    add_fact(conn, {JAN: [("SALARY_CTR", 5)]})
    articles = all_articles(budget=100, historical=1)
    articles["PATENTS"]["historical"] = None
    add_limits_input(conn, articles, {code: {"limit": 1000} for code in GGE_CODES})

    result = report(conn)
    overhead = group(result, "OVERHEAD")

    assert (overhead.official.status, overhead.official.status_reason) == (
        "NO_DATA",
        "MEMBER_NO_DATA",
    )
    assert overhead.official.missing_members == ("PATENTS",)
    assert overhead.official.accumulated is None
    # У остальных групп данных хватает.
    assert group(result, "MATERIALS").official.status == "WITHIN_LIMIT"


def test_gge_member_zero_is_valid(conn: Connection) -> None:
    add_fact(conn, {JAN: [("SOCIAL_INS", 10)]})
    add_limits_input(
        conn,
        {
            "SALARY_NTH": {"budget": 100, "historical": 0},
            "SOCIAL_INS_NTH": {"budget": 100, "historical": 5},
        },
        {"DIRECT_LABOR_NTH": {"limit": 30}},
    )

    labor = group(report(conn), "DIRECT_LABOR_NTH").official

    assert (labor.current_actual, labor.accumulated) == (rub("10.00"), rub("15.00"))
    assert (labor.status, labor.utilization_pct, labor.remaining) == (
        "WITHIN_LIMIT",
        rub("50.00"),
        rub("15.00"),
    )


def test_gge_adjustment_is_shown_but_not_subtracted_again(conn: Connection) -> None:
    add_fact(conn, {JAN: [("MATERIALS", 60)]})
    add_limits_input(
        conn,
        {"MATERIALS": {"budget": 1000, "historical": 20}},
        {"MATERIALS": {"limit": 100, "adjustment": 30, "note": "синтетическая корректировка"}},
    )

    materials = group(report(conn), "MATERIALS")

    assert (materials.limit, materials.adjustment, materials.adjustment_note) == (
        rub("100"),
        rub("30"),
        "синтетическая корректировка",
    )
    # 80 из итогового лимита 100 — 80 %, а не 80 из 70.
    assert (materials.official.utilization_pct, materials.official.remaining) == (
        rub("80.00"),
        rub("20.00"),
    )
    assert materials.official.status == "WITHIN_LIMIT"


def test_gge_group_exceeded(conn: Connection) -> None:
    add_fact(conn, {JAN: [("SUBCONTRACT_PIR", 100)]})
    add_limits_input(
        conn, {"SUBCONTRACT_PIR": {"budget": 1000, "historical": 50}}, {"PIR": {"limit": 120}}
    )

    pir = group(report(conn), "PIR").official

    assert (pir.status, pir.exceedance_pct, pir.utilization_pct) == (
        "EXCEEDED",
        rub("25.00"),
        rub("125.00"),
    )


def test_gge_detail_lists_member_rows(conn: Connection) -> None:
    add_fact(conn, {JAN: [("SALARY", 7), ("SOCIAL_INS", 3)]})
    add_limits_input(
        conn,
        {"SALARY_NTH": {"budget": 100}, "SOCIAL_INS_NTH": {"budget": 100}},
        {"DIRECT_LABOR_NTH": {"limit": 50}},
    )

    detail = gge_group_detail_from_context(
        build_limits_context(conn, year=YEAR), "DIRECT_LABOR_NTH"
    )

    assert [item.code for item in detail.members] == ["SALARY_NTH", "SOCIAL_INS_NTH"]
    assert [item.official.current_actual for item in detail.members] == [
        rub("7.00"),
        rub("3.00"),
    ]
    assert detail.group.official.current_actual == rub("10.00")


# --- версии -------------------------------------------------------------------------------------


def test_limits_input_version_switch_and_rollback(conn: Connection) -> None:
    add_fact(conn, {JAN: [("MATERIALS", 10)]})
    first = add_limits_input(conn, {"MATERIALS": {"budget": 100}})
    second = add_limits_input(conn, {"MATERIALS": {"budget": 200}})

    switched = report(conn)
    activate_limits(conn, first)  # откат переключает указатель на прежнюю версию
    restored = report(conn)

    assert (switched.meta.limits_input_batch_id, article(switched, "MATERIALS").budget) == (
        second,
        rub("200"),
    )
    assert (restored.meta.limits_input_batch_id, article(restored, "MATERIALS").budget) == (
        first,
        rub("100"),
    )
    assert article(restored, "MATERIALS").official.utilization_pct == rub("10.00")


def test_fin_fact_version_switch_changes_limits(conn: Connection) -> None:
    first = add_fact(conn, {JAN: [("MATERIALS", 10)]})
    add_limits_input(conn, {"MATERIALS": {"budget": 100}})
    before = article(report(conn), "MATERIALS").official.current_actual

    add_fact(conn, {JAN: [("MATERIALS", 25)]})
    switched = article(report(conn), "MATERIALS").official.current_actual
    execute(
        conn,
        "UPDATE dataset_version_active SET batch_id = :batch "
        "WHERE dataset_type = 'FIN_FACT' AND period_id = :period",
        batch=first,
        period=JAN,
    )
    restored = article(report(conn), "MATERIALS").official.current_actual

    assert (before, switched, restored) == (rub("10.00"), rub("25.00"), rub("10.00"))


# --- доступность и снимок ------------------------------------------------------------------------


def test_availability_is_year_specific(conn: Connection) -> None:
    add_limits_input(conn, {"MATERIALS": {"budget": 100}}, year=YEAR - 1)

    assert report(conn).meta.available is False
    assert calculate_limits(conn, year=YEAR).available is False
    assert build_calculation_context(conn, year=YEAR).limits.available is False
    assert calculate_limits(conn, year=YEAR - 1).available is True
    assert build_calculation_context(conn, year=YEAR - 1).limits.available is True

    add_limits_input(conn, {"MATERIALS": {"budget": 100}})

    assert report(conn).meta.available is True
    assert build_calculation_context(conn, year=YEAR).limits.reason is None


def test_limits_actual_snapshot_is_never_used(conn: Connection) -> None:
    add_fact(conn, {JAN: [("MATERIALS", 5)]})
    snapshot = create_batch(conn, dataset_type="LIMITS_ACTUAL_SNAPSHOT", periods=[JAN])
    execute(
        conn,
        "INSERT INTO fact_limit_actual_snapshot "
        "(import_batch_id, limit_article_id, year, as_of_date, actual_year_rub) "
        "SELECT :batch, limit_article_id, :year, :as_of, 999999 FROM dim_limit_article",
        batch=snapshot,
        year=YEAR,
        as_of=date(YEAR, 9, 1),
    )
    execute(
        conn,
        "INSERT INTO dataset_version_active (dataset_type, plan_version_id, period_id, batch_id) "
        "VALUES ('LIMITS_ACTUAL_SNAPSHOT', NULL, :period, :batch)",
        period=JAN,
        batch=snapshot,
    )

    with recorded_queries(conn) as statements:
        result = report(conn)
        availability = build_calculation_context(conn, year=YEAR).limits

    assert not any("fact_limit_actual_snapshot" in statement for statement in statements)
    assert (result.meta.available, availability.available) == (False, False)
    assert availability.reason == "NO_LIMITS_INPUT"
    assert article(result, "MATERIALS").official.current_actual == rub("5.00")


# --- ошибки и запросы ---------------------------------------------------------------------------


def test_unknown_article_and_group_are_not_found(conn: Connection) -> None:
    context = build_limits_context(conn, year=YEAR)

    with pytest.raises(LimitArticleNotFoundError):
        article_detail_from_context(context, "NO_SUCH_ARTICLE")
    with pytest.raises(GgeGroupNotFoundError):
        gge_group_detail_from_context(context, "NO_SUCH_GROUP")


def test_limits_read_each_source_once_without_per_article_queries(conn: Connection) -> None:
    add_fact(conn, {JAN: [("MATERIALS", 5)], FEB: [("FUEL", 1)]})
    add_limits_input(conn, all_articles(budget=100), {code: {"limit": 100} for code in GGE_CODES})

    with recorded_queries(conn) as statements:
        context = build_limits_context(conn, year=YEAR)
        report_result = calculate_limits_report(conn, year=YEAR)
        article_detail_from_context(context, "TRANSPORT_SERVICES")
        gge_group_detail_from_context(context, "OVERHEAD")

    # Контекст — 8 запросов при активной загрузке; детализации запросов не добавляют.
    assert len(statements) == 16
    assert len(report_result.articles) == 19
    for table in (
        "dim_period",
        "dataset_version_active",
        "dim_limit_article",
        "dim_gge_group",
        "map_limit_article_category",
        "fact_limit_input",
        "fact_gge_limit_input",
        "fact_finance",
    ):
        assert sum(1 for statement in statements if f"FROM {table} " in f"{statement} ") == 2, table


def test_without_limits_input_context_reads_six_sources(conn: Connection) -> None:
    add_fact(conn, {JAN: [("MATERIALS", 5)]})

    with recorded_queries(conn) as statements:
        build_limits_context(conn, year=YEAR)

    assert len(statements) == 6
