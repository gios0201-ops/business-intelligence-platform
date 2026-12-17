# Modified for the Nova BI demo edition. See NOTICE.
"""Выгрузка лимитов в XLSX (фаза 2.3C3/2.3D): те же значения, без пересчёта, NULL не ноль."""

from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any

from openpyxl import load_workbook

from app.services.calculations import limits_export
from app.services.calculations.dto import (
    GgeGroupResult,
    GgeMeasures,
    LimitArticleResult,
    LimitMeasures,
    LimitsMetadata,
    LimitsReport,
)

YEAR = 2027
FIRST_ROW = 5  # заголовок листа, пояснение, пустая строка, шапка таблицы


def measures(
    current: str | None,
    accumulated: str | None,
    *,
    status: str,
    reason: str | None = None,
    remaining: str | None = None,
    remaining_pct: str | None = None,
    utilization: str | None = None,
    exceedance: str | None = None,
    warning: bool | None = None,
) -> LimitMeasures:
    def dec(value: str | None) -> Decimal | None:
        return None if value is None else Decimal(value)

    return LimitMeasures(
        current_actual=dec(current),
        accumulated=dec(accumulated),
        remaining=dec(remaining),
        remaining_pct=dec(remaining_pct),
        utilization_pct=dec(utilization),
        exceedance_pct=dec(exceedance),
        status=status,
        status_reason=reason,
        warning=warning,
        periods=(YEAR * 100 + 1,),
    )


def article(
    code: str, official: LimitMeasures, preliminary: LimitMeasures, **kwargs: Any
) -> LimitArticleResult:
    values: dict[str, Any] = {
        "name": f"Статья {code}",
        "section": "TMC",
        "sort_order": 1,
        "gge_group_code": None,
        "in_limits_input": True,
        "budget": Decimal("100.00"),
        "historical_actual": Decimal("10.00"),
        "historical_actual_date": date(YEAR, 1, 1),
        "note": None,
        "flags": (),
        "mapping": (),
    }
    values.update(kwargs)
    return LimitArticleResult(code=code, official=official, preliminary=preliminary, **values)


def gge(
    code: str, official: GgeMeasures, preliminary: GgeMeasures, **kwargs: Any
) -> GgeGroupResult:
    values: dict[str, Any] = {
        "name": f"Группа {code}",
        "sort_order": 1,
        "members": ("A",),
        "limit": Decimal("500.00"),
        "adjustment": None,
        "adjustment_note": None,
    }
    values.update(kwargs)
    return GgeGroupResult(code=code, official=official, preliminary=preliminary, **values)


def gge_measures(accumulated: str | None, status: str, **kwargs: Any) -> GgeMeasures:
    values: dict[str, Any] = {
        "current_actual": None if accumulated is None else Decimal(accumulated),
        "accumulated": None if accumulated is None else Decimal(accumulated),
        "remaining": None,
        "utilization_pct": None,
        "exceedance_pct": None,
        "status_reason": None,
        "missing_members": (),
    }
    values.update(kwargs)
    return GgeMeasures(status=status, **values)


META = LimitsMetadata(
    year=YEAR,
    available=True,
    reason=None,
    limits_input_batch_id=7,
    limits_input_version_no=2,
    limits_as_of_date=date(YEAR, 9, 21),
    historical_actual_date=date(YEAR, 1, 1),
    official_periods=(YEAR * 100 + 1, YEAR * 100 + 2),
    preliminary_periods=(YEAR * 100 + 1, YEAR * 100 + 2, YEAR * 100 + 3),
)

REPORT = LimitsReport(
    meta=META,
    articles=(
        article(
            "WITHIN",
            measures(
                "0.00",
                "10.00",
                status="WITHIN_LIMIT",
                remaining="90.00",
                remaining_pct="90.00",
                utilization="10.00",
                exceedance="0.00",
                warning=False,
            ),
            measures(
                "25.00",
                "35.00",
                status="WITHIN_LIMIT",
                remaining="65.00",
                remaining_pct="65.00",
                utilization="35.00",
                exceedance="0.00",
                warning=False,
            ),
        ),
        article(
            "OVER",
            measures(
                "120.00",
                "130.00",
                status="EXCEEDED",
                remaining="-30.00",
                remaining_pct="-30.00",
                utilization="130.00",
                exceedance="30.00",
                warning=True,
            ),
            measures(
                "120.00",
                "130.00",
                status="EXCEEDED",
                remaining="-30.00",
                remaining_pct="-30.00",
                utilization="130.00",
                exceedance="30.00",
                warning=True,
            ),
        ),
        article(
            "NODATA",
            measures("5.00", None, status="NO_DATA", reason="NO_HISTORICAL_ACTUAL"),
            measures("5.00", None, status="NO_DATA", reason="NO_HISTORICAL_ACTUAL"),
            budget=None,
            historical_actual=None,
            historical_actual_date=None,
        ),
    ),
    gge_groups=(
        gge(
            "MATERIALS",
            gge_measures(
                "200.00",
                "WITHIN_LIMIT",
                remaining=Decimal("300.00"),
                utilization_pct=Decimal("40.00"),
                exceedance_pct=Decimal("0.00"),
            ),
            gge_measures(
                "250.00",
                "WITHIN_LIMIT",
                remaining=Decimal("250.00"),
                utilization_pct=Decimal("50.00"),
                exceedance_pct=Decimal("0.00"),
            ),
            adjustment=Decimal("30.00"),
            adjustment_note="синтетическая корректировка",
        ),
        gge(
            "OVERHEAD",
            gge_measures(
                None, "NO_DATA", status_reason="MEMBER_NO_DATA", missing_members=("NODATA",)
            ),
            gge_measures(
                None, "NO_DATA", status_reason="MEMBER_NO_DATA", missing_members=("NODATA",)
            ),
            members=("WITHIN", "NODATA"),
        ),
    ),
)


def sheets(content: bytes) -> dict[str, list[tuple[Any, ...]]]:
    book = load_workbook(BytesIO(content))
    return {
        sheet.title: [tuple(row) for row in sheet.iter_rows(values_only=True)]
        for sheet in book.worksheets
    }


def header_and_rows(rows: list[tuple[Any, ...]]) -> tuple[tuple[Any, ...], list[dict[str, Any]]]:
    header = rows[FIRST_ROW - 2]
    return header, [dict(zip(header, row, strict=True)) for row in rows[FIRST_ROW - 1 :]]


def test_sheets_and_file_name() -> None:
    content = limits_export.workbook_bytes(REPORT)

    assert list(sheets(content)) == ["Лимиты по статьям", "Лимиты ГГЭ", "Метаданные"]
    assert limits_export.file_name(META) == "nova-bi-limits-2027.xlsx"


def test_article_rows_keep_order_and_have_no_total_row() -> None:
    _, rows = header_and_rows(sheets(limits_export.workbook_bytes(REPORT))["Лимиты по статьям"])

    assert [row["Код"] for row in rows] == ["WITHIN", "OVER", "NODATA"]
    assert all(row["Статья"] and "итог" not in str(row["Статья"]).lower() for row in rows)


def test_official_and_preliminary_are_separate_columns() -> None:
    _, rows = header_and_rows(sheets(limits_export.workbook_bytes(REPORT))["Лимиты по статьям"])
    within = rows[0]

    assert within["Накоплено (офиц.)"] == 10
    assert within["Накоплено (предв.)"] == 35
    assert within["Использовано, % (офиц.)"] == 10
    assert within["Использовано, % (предв.)"] == 35


def test_null_is_empty_cell_and_real_zero_stays_zero() -> None:
    _, rows = header_and_rows(sheets(limits_export.workbook_bytes(REPORT))["Лимиты по статьям"])
    within, over, no_data = rows

    # Настоящий ноль факта года и нулевое превышение в лимите — числа 0.
    assert within["Факт года (офиц.)"] == 0 and within["Факт года (офиц.)"] is not None
    assert within["Превышение, % (офиц.)"] == 0
    # «Нет данных» — пустые ячейки, а не ноль.
    for column in (
        "Бюджет",
        "Исторический факт",
        "Накоплено (офиц.)",
        "Остаток (офиц.)",
        "Использовано, % (офиц.)",
        "Превышение, % (офиц.)",
        "Остаток меньше 10 % (офиц.)",
    ):
        assert no_data[column] is None, column
    assert no_data["Факт года (офиц.)"] == 5
    assert (no_data["Статус (офиц.)"], no_data["Причина «нет данных» (офиц.)"]) == (
        "Нет данных",
        "исторический факт не задан",
    )
    assert (over["Статус (офиц.)"], over["Превышение, % (офиц.)"]) == ("Превышение", 30)
    assert (within["Остаток меньше 10 % (офиц.)"], over["Остаток меньше 10 % (офиц.)"]) == (
        "нет",
        "да",
    )


def test_gge_sheet_shows_final_limit_adjustment_and_missing_members() -> None:
    _, rows = header_and_rows(sheets(limits_export.workbook_bytes(REPORT))["Лимиты ГГЭ"])
    materials, overhead = rows

    assert materials["Лимит ГГЭ (итоговый)"] == 500
    assert materials["Корректировка (справочно)"] == 30
    assert materials["Комментарий к корректировке"] == "синтетическая корректировка"
    assert materials["Использовано, % (офиц.)"] == 40
    assert (overhead["Статус (офиц.)"], overhead["Статьи без данных (офиц.)"]) == (
        "Нет данных",
        "NODATA",
    )
    assert overhead["Накоплено (офиц.)"] is None


def test_metadata_for_unavailable_year_says_so_without_values() -> None:
    unavailable = LimitsReport(
        meta=LimitsMetadata(
            year=YEAR,
            available=False,
            reason="NO_LIMITS_INPUT",
            limits_input_batch_id=None,
            limits_input_version_no=None,
            limits_as_of_date=None,
            historical_actual_date=None,
            official_periods=(),
            preliminary_periods=(),
        ),
        articles=(),
        gge_groups=(),
    )

    meta = dict(sheets(limits_export.workbook_bytes(unavailable))["Метаданные"][1:])

    assert meta["Лимиты года загружены"] == "нет"
    assert meta["Причина"] == "лимиты года не загружены"
    assert meta["Дата актуальности файла загрузки"] is None
    assert meta["Дата актуальности BI"] == "не задана: показан год целиком"
    assert meta["Официальный факт по"] is None


def test_same_report_gives_same_business_cells() -> None:
    first = sheets(limits_export.workbook_bytes(REPORT))
    second = sheets(limits_export.workbook_bytes(REPORT))

    assert first == second
    meta = dict(first["Метаданные"][1:])
    assert meta["Официальный факт по"] == "02.2027"
    assert meta["Предварительные месяцы"] == "01.2027, 02.2027, 03.2027"
