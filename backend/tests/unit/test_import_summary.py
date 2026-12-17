# Modified for the Nova BI demo edition. See NOTICE.
"""Сводка загрузки для предпросмотра: агрегаты по наборам и формат хранения (этап 11)."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.services.imports.application import summary
from app.services.imports.references import ReferenceData
from app.services.imports.templates.records import (
    SITE_SOURCE_EXPLICIT,
    FinanceFactRecord,
    GgeLimitInputRecord,
    HeadcountRecord,
    LimitActualSnapshotRecord,
    LimitInputRecord,
    OpeningBalanceRecord,
    PlanFinanceRecord,
)
from tests.unit.conftest import (
    ARTICLE_MATERIALS,
    ARTICLE_NO_GGE,
    ARTICLE_SALARY,
    CATEGORY_ADVANCE,
    CATEGORY_NO_SITE,
    CATEGORY_SALARY,
    GGE_DIRECT_LABOR,
    GGE_MATERIALS,
    GROUP_PAYROLL,
    NAME_ARTICLE_MATERIALS,
    NAME_ARTICLE_NO_GGE,
    NAME_ARTICLE_SALARY,
    NAME_ARTICLE_UNCONFIRMED,
    NAME_DUPLICATED,
    NAME_GGE_DIRECT_LABOR,
    NAME_GGE_MATERIALS,
    NAME_GROUP_INCOME,
    NAME_GROUP_PAYROLL,
    NAME_NO_SITE,
    NAME_RSIS,
    NAME_SITE_CTR,
    NAME_WORKERS,
    PERSONNEL_RSIS,
    PERSONNEL_WORKERS,
    SITE_CTR,
    SITE_NTH,
)


def fact(row: int, period: int, category: int, amount: str) -> FinanceFactRecord:
    return FinanceFactRecord(
        row_no=row,
        period_id=period,
        operation_date=date(period // 100, period % 100, 10),
        shift_rule=0,
        category_id=category,
        site_id=SITE_NTH,
        site_source=SITE_SOURCE_EXPLICIT,
        amount_rub=Decimal(amount),
        description=None,
    )


def test_finance_fact_is_summed_by_group_in_reference_order(references: ReferenceData) -> None:
    records = [
        fact(2, 202701, CATEGORY_SALARY, "100.10"),
        fact(3, 202701, CATEGORY_ADVANCE, "0.01"),
        fact(4, 202702, CATEGORY_NO_SITE, "-20.00"),
        fact(5, 202702, CATEGORY_ADVANCE, "5.00"),
    ]

    result = summary.build_summary("FIN_FACT", records, references, (202702, 202701))

    assert (result.dimension, result.measure) == ("GROUP", "AMOUNT")
    assert result.periods == (202701, 202702)
    assert [(line.label, line.amount_rub, line.values) for line in result.lines] == [
        (NAME_GROUP_INCOME, Decimal("5.01"), 2),
        (NAME_GROUP_PAYROLL, Decimal("80.10"), 2),
    ]
    assert result.total_amount_rub == Decimal("85.11")
    assert result.as_of_dates == ()


def test_finance_plan_uses_group_of_the_row(references: ReferenceData) -> None:
    records = [
        PlanFinanceRecord(2, 202701, GROUP_PAYROLL, None, None, Decimal("7.50")),
        PlanFinanceRecord(3, 202702, GROUP_PAYROLL, CATEGORY_SALARY, SITE_CTR, Decimal("2.50")),
    ]

    result = summary.build_summary("FIN_PLAN", records, references, (202701, 202702))

    assert [(line.label, line.amount_rub, line.values) for line in result.lines] == [
        (NAME_GROUP_PAYROLL, Decimal("10.00"), 2)
    ]
    assert result.total_amount_rub == Decimal("10.00")


def test_headcount_counts_values_and_keeps_null_apart(references: ReferenceData) -> None:
    records = [
        HeadcountRecord(2, 202701, PERSONNEL_RSIS, "FACT", Decimal("3")),
        HeadcountRecord(3, 202701, PERSONNEL_WORKERS, "FACT", Decimal("0")),
        HeadcountRecord(4, 202702, PERSONNEL_WORKERS, "FACT", None),
    ]

    result = summary.build_summary("HEADCOUNT_FACT", records, references, (202701, 202702))

    assert [(line.label, line.amount_rub, line.values) for line in result.lines] == [
        (NAME_WORKERS, None, 1),
        (NAME_RSIS, None, 1),
    ]
    assert (result.dimension, result.measure) == ("PERSONNEL_GROUP", None)
    assert result.total_amount_rub is None
    assert result.empty_values == 1


def test_opening_balance_keeps_company_level_row_without_label(
    references: ReferenceData,
) -> None:
    records = [
        OpeningBalanceRecord(2, 2027, SITE_CTR, date(2027, 1, 1), Decimal("1.00")),
        OpeningBalanceRecord(3, 2027, None, date(2027, 1, 1), Decimal("2.00")),
    ]

    result = summary.build_summary("OPENING_BALANCE", records, references, (202701,))

    assert [(line.label, line.amount_rub) for line in result.lines] == [
        (None, Decimal("2.00")),
        (NAME_SITE_CTR, Decimal("1.00")),
    ]
    assert result.total_amount_rub == Decimal("3.00")


def test_limits_show_articles_and_as_of_dates(references: ReferenceData) -> None:
    as_of = date(2027, 3, 1)
    inputs = [
        LimitInputRecord(
            2, ARTICLE_MATERIALS, as_of.year, as_of, Decimal("12"), None, None, None, None
        ),
        LimitInputRecord(
            3, ARTICLE_SALARY, as_of.year, as_of, None, Decimal("5"), None, None, None
        ),
    ]
    snapshot = [LimitActualSnapshotRecord(2, ARTICLE_SALARY, 2027, as_of, Decimal("4.25"))]

    limits = summary.build_summary("LIMITS_INPUT", inputs, references, (202701,))
    actual = summary.build_summary("LIMITS_ACTUAL_SNAPSHOT", snapshot, references, (202701,))

    assert [(line.label, line.amount_rub) for line in limits.lines] == [
        (NAME_ARTICLE_SALARY, None),
        (NAME_ARTICLE_MATERIALS, Decimal("12")),
    ]
    assert (limits.measure, actual.measure) == ("BUDGET", "ACTUAL_YEAR")
    assert limits.total_amount_rub == Decimal("12")
    assert limits.as_of_dates == (as_of,)
    assert actual.total_amount_rub == Decimal("4.25")


def test_json_round_trip_keeps_exact_money(references: ReferenceData) -> None:
    original = summary.build_summary(
        "FIN_FACT", [fact(2, 202701, CATEGORY_SALARY, "123456789.005")], references, (202701,)
    )

    restored = summary.from_json(summary.to_json(original))

    rounded = Decimal("123456789.01")
    assert restored == replace(
        original,
        total_amount_rub=rounded,
        lines=(replace(original.lines[0], amount_rub=rounded),),
    )
    assert restored.total_amount_rub == Decimal("123456789.01")
    assert restored.lines[0].amount_rub == Decimal("123456789.01")
    assert b"123456789.01" in summary.to_json(original)


def _limits_v2(references: ReferenceData) -> summary.ImportSummary:
    as_of = date(2026, 9, 21)
    records = [
        LimitInputRecord(
            2,
            ARTICLE_SALARY,
            as_of.year,
            as_of,
            Decimal("10.00"),
            None,
            Decimal("3.00"),
            date(2026, 1, 1),
            "бюджет",
        ),
        LimitInputRecord(3, ARTICLE_MATERIALS, as_of.year, as_of, None, None, None, None, None),
        LimitInputRecord(
            4, ARTICLE_NO_GGE, as_of.year, as_of, Decimal("5.00"), None, Decimal("0.00"), None, None
        ),
        GgeLimitInputRecord(
            2, GGE_MATERIALS, Decimal("2345678912.00"), Decimal("345678000.00"), "субподрядчики"
        ),
        GgeLimitInputRecord(3, GGE_DIRECT_LABOR, Decimal("1234567891.00"), None, None),
    ]
    return summary.build_summary("LIMITS_INPUT", records, references, (202601,))


def test_limits_v2_preview_lists_articles_and_gge_groups(references: ReferenceData) -> None:
    limits = _limits_v2(references).limits

    assert limits is not None
    assert limits.as_of_date == date(2026, 9, 21)
    salary, materials, smr = limits.articles
    assert (salary.name, salary.section, salary.gge_group) == (
        NAME_ARTICLE_SALARY,
        "PERSONNEL",
        NAME_GGE_DIRECT_LABOR,
    )
    assert (salary.mapping_status, salary.categories) == ("CONFIRMED", ("Заработная плата + НДФЛ",))
    assert salary.note == "бюджет" and salary.historical_actual_as_of == date(2026, 1, 1)
    # Пустые значения остаются пустыми: NULL ≠ 0.
    assert (materials.budget_rub, materials.historical_actual_rub) == (None, None)
    assert materials.categories == (NAME_NO_SITE,)
    assert (smr.name, smr.gge_group, smr.historical_actual_rub) == (
        NAME_ARTICLE_NO_GGE,
        None,
        Decimal("0.00"),
    )
    assert smr.categories == (NAME_DUPLICATED,)
    # Группы — в порядке справочника; состав — статьи справочника группы.
    labor, materials_group = limits.gge_groups
    assert (labor.name, labor.limit_rub, labor.adjustment_rub) == (
        NAME_GGE_DIRECT_LABOR,
        Decimal("1234567891.00"),
        None,
    )
    assert labor.members == (NAME_ARTICLE_SALARY, NAME_ARTICLE_UNCONFIRMED)
    assert (materials_group.name, materials_group.adjustment_note) == (
        NAME_GGE_MATERIALS,
        "субподрядчики",
    )
    assert materials_group.members == (NAME_ARTICLE_MATERIALS,)
    # Сумма заданных бюджетов, а не бюджет проекта.
    assert limits.budget_total_rub == Decimal("15.00")


def test_limits_v2_preview_survives_json_round_trip(references: ReferenceData) -> None:
    original = _limits_v2(references)

    restored = summary.from_json(summary.to_json(original))

    assert restored == original
    assert restored.limits is not None
    assert restored.limits.gge_groups[1].adjustment_rub == Decimal("345678000.00")
    assert restored.limits.gge_groups[1].adjustment_note == "субподрядчики"


def test_summary_without_limits_block_is_still_read(references: ReferenceData) -> None:
    """Сводки, сохранённые до фазы 2.3B, не содержат ключа `limits`."""
    document = (
        b'{"format_version": 1, "dimension": "LIMIT_ARTICLE", "measure": "BUDGET",'
        b' "periods": [202601], "total_amount_rub": "12.00", "lines": [], "as_of_dates":'
        b' ["2026-09-07"], "empty_values": 0}'
    )
    restored = summary.from_json(document)
    assert restored.limits is None
    assert restored.as_of_dates == (date(2026, 9, 7),)


def test_other_datasets_have_no_limits_block(references: ReferenceData) -> None:
    fin = summary.build_summary(
        "FIN_FACT", [fact(2, 202701, CATEGORY_SALARY, "1")], references, (202701,)
    )
    assert fin.limits is None
    assert b'"limits": null' in summary.to_json(fin)


@pytest.mark.parametrize(
    "payload",
    [
        b"not json",
        b'{"format_version": 2}',
        b'{"format_version": 1, "periods": [202701]}',
        b'{"format_version": 1, "dimension": "USER", "measure": null, "periods": [],'
        b' "total_amount_rub": null, "lines": [], "as_of_dates": [], "empty_values": 0}',
        b"\xff\xfe",
        b"[1]",
        b'{"format_version": 1, "dimension": "LIMIT_ARTICLE", "measure": "BUDGET", "periods": [],'
        b' "total_amount_rub": null, "lines": [], "as_of_dates": [], "empty_values": 0,'
        b' "limits": [1]}',
    ],
)
def test_damaged_summary_is_reported(payload: bytes) -> None:
    with pytest.raises(summary.SummaryFormatError):
        summary.from_json(payload)
