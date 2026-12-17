# Modified for the Nova BI demo edition. See NOTICE.
"""Выгрузка текущего аналитического среза в XLSX.

Выгружается ровно то, что посчитано для ответа Dashboard: те же числа, тот же снимок
данных, тот же фильтр. Новых правил здесь нет — файл только раскладывает уже готовые
значения по листам.

Правила, которые обязаны сохраниться и в файле:

* отсутствие данных остаётся пустой ячейкой и никогда не становится нулём (D45);
* открытый период помечен как предварительный;
* проценты не пересчитываются: берутся те же, что в API; процент, не рассчитанный по D59
  (нулевая база, значение и база разных знаков), записывается как «н/з», а не пустой ячейкой;
* фильтр записан на листе «Сводка», чтобы файл нельзя было принять за полные данные.

Суммы пишутся числами (`Decimal`), а не строками: файл предназначен для дальнейших
расчётов в Excel. Формул в файле нет — только значения.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any, Final

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.services.calculations.dto import (
    DashboardCalculations,
    DriverSet,
    FactDetails,
    Metrics,
    PeriodRef,
)
from app.services.calculations.period_context import MODE_MONTH, MODE_QUARTER

XLSX_MEDIA_TYPE: Final = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MONEY_FORMAT: Final = "#,##0.00"
PERCENT_FORMAT: Final = "#,##0.00"
DATE_FORMAT: Final = "DD.MM.YYYY"

_HEADER_FILL: Final = PatternFill("solid", fgColor="FFE8EEF7")
_HEADER_FONT: Final = Font(bold=True)
_TITLE_FONT: Final = Font(bold=True, size=12)

SHEET_SUMMARY: Final = "Сводка"
SHEET_PLAN_FACT: Final = "План-факт"
SHEET_COMPARISON: Final = "Сравнение периодов"
SHEET_DRIVERS: Final = "Драйверы"
SHEET_DETAIL: Final = "Детализация"

PRELIMINARY_NOTE: Final = "Предварительные данные открытого периода"
# Процент не рассчитан по правилу D59 — это не отсутствие данных: сумма в рублях есть.
NOT_MEANINGFUL: Final = "н/з"
NOT_MEANINGFUL_NOTE: Final = (
    "не рассчитывается: база нулевая или значение и база разных знаков (D59); "
    "отклонение в рублях показано"
)


def period_label_of(
    *, year: int, month: int | None, quarter: int | None, period_range: tuple[int, int] | None
) -> str:
    """Человекочитаемое обозначение периода для имени файла и заголовка."""
    if period_range is not None:
        first, last = period_range
        return f"{year}-{first:02d}_{year}-{last:02d}"
    if quarter is not None:
        return f"{year}-Q{quarter}"
    if month is not None:
        return f"{year}-{month:02d}"
    return f"{year}-YTD"


def period_label(result: DashboardCalculations) -> str:
    """Обозначение периода среза Dashboard."""
    return period_label_of(
        year=result.year,
        month=result.month,
        quarter=result.quarter,
        period_range=result.period_range,
    )


def file_name(result: DashboardCalculations) -> str:
    """Имя файла отражает период и фильтр: срез нельзя перепутать с полными данными."""
    parts = ["nova-bi", "analytics", period_label(result)]
    group = result.filters.get("group")
    category = result.filters.get("category")
    if category:
        parts.append(category.lower())
    elif group:
        parts.append(group.lower())
    return "-".join(parts) + ".xlsx"


def _header(sheet: Worksheet, row: int, titles: Sequence[str]) -> None:
    for index, title in enumerate(titles, start=1):
        cell = sheet.cell(row=row, column=index, value=title)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(vertical="center", wrap_text=True)


def _widths(sheet: Worksheet, widths: Sequence[int]) -> None:
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width


_DANGEROUS_FORMULA_PREFIXES: Final = ("=", "+", "-", "@", "\t", "\r", "|")


def _sanitize_formula_value(value: Any) -> Any:
    """Нейтрализует CSV/Excel Formula Injection (CWE-1236).

    Если строковое значение начинается со служебных символов Excel-формул
    (=, +, -, @, |, табуляция, возврат каретки), значение предваряется
    апострофом ('), чтобы табличные процессоры трактовали ячейку строго как текст.
    Одиночные дефисы / тире ('-', '—', '–') не считаются формулами.
    """
    if isinstance(value, str) and value:
        if value in ("-", "—", "–"):
            return value
        if value.startswith(_DANGEROUS_FORMULA_PREFIXES):
            return f"'{value}"
    return value


def _write(
    sheet: Worksheet, row: int, values: Sequence[Any], *, formats: Sequence[str | None]
) -> None:
    for index, (value, number_format) in enumerate(zip(values, formats, strict=True), start=1):
        cell = sheet.cell(row=row, column=index, value=_sanitize_formula_value(value))
        if value is not None and not isinstance(value, str) and number_format is not None:
            cell.number_format = number_format


def _pct(value: Decimal | None, reason: str | None) -> Decimal | str | None:
    """Процент для ячейки: число, «н/з» по D59 или пустая ячейка, если данных нет (D45)."""
    if value is None and reason is not None:
        return NOT_MEANINGFUL
    return value


def _metrics_row(name: str, values: Metrics) -> tuple[Any, ...]:
    return (
        name,
        values.fact,
        values.plan,
        values.variance_amount,
        _pct(values.variance_pct, values.pct_reason),
        _pct(values.progress_pct, values.pct_reason),
    )


_METRIC_FORMATS: Final = (
    None,
    MONEY_FORMAT,
    MONEY_FORMAT,
    MONEY_FORMAT,
    PERCENT_FORMAT,
    PERCENT_FORMAT,
)


def _summary_sheet(book: Workbook, result: DashboardCalculations) -> None:
    sheet = book.active
    sheet.title = SHEET_SUMMARY
    _widths(sheet, (38, 18, 18, 18, 14, 14))
    meta = result.finance.metadata

    sheet.cell(row=1, column=1, value="Nova BI — аналитический срез").font = _TITLE_FONT
    rows: list[tuple[str, Any]] = [
        ("Период", period_label(result)),
        ("Режим", meta.mode),
        ("Месяцы среза", _periods_text(meta.periods)),
        ("Статус периода", meta.period_status or "—"),
        ("Предварительные данные", "да" if meta.preliminary else "нет"),
        ("Факт закрыт по", _period_text(meta.fact_through_period)),
        ("Версия плана", meta.plan_version_code or "—"),
        ("Начальный остаток подтверждён", _confirmed_text(meta.opening_balance_confirmed)),
        ("Фильтр: группа", result.filters.get("group") or "все"),
        ("Фильтр: категория", result.filters.get("category") or "все"),
        (f"Проценты «{NOT_MEANINGFUL}»", NOT_MEANINGFUL_NOTE),
        ("Выгружено (UTC)", datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")),
    ]
    row = 3
    for title, value in rows:
        sheet.cell(row=row, column=1, value=title).font = _HEADER_FONT
        sheet.cell(row=row, column=2, value=_sanitize_formula_value(value))
        row += 1

    row += 1
    _header(
        sheet,
        row,
        ("Показатель", "Факт", "План", "Отклонение, ₽", "Отклонение, %", "Выполнение, %"),
    )
    row += 1
    for name, values in (
        ("Доходы", result.finance.total_income),
        ("Расходы", result.finance.total_expenses),
        ("Денежный результат", result.finance.net_cashflow),
    ):
        _write(sheet, row, _metrics_row(name, values), formats=_METRIC_FORMATS)
        row += 1
    for group in result.finance.groups:
        _write(sheet, row, _metrics_row(group.name, group.metrics), formats=_METRIC_FORMATS)
        row += 1

    if meta.preliminary:
        row += 1
        sheet.cell(row=row, column=1, value=PRELIMINARY_NOTE)
        row += 1

    ytd = result.ytd
    if ytd is not None and meta.mode != "YTD":
        # Накопленный итог отделён от выбранного периода: открытый месяц в него не входит.
        row += 1
        span = (
            f"{_period_text(ytd.periods[0])} — {_period_text(ytd.periods[-1])}"
            if ytd.periods
            else "закрытых месяцев нет"
        )
        sheet.cell(
            row=row, column=1, value=f"С начала года (закрытые месяцы): {span}"
        ).font = _TITLE_FONT
        row += 1
        _header(
            sheet,
            row,
            ("Показатель", "Факт", "План", "Отклонение, ₽", "Отклонение, %", "Выполнение, %"),
        )
        row += 1
        for name, values in (
            ("Доходы", ytd.total_income),
            ("Расходы", ytd.total_expenses),
            ("Денежный результат", ytd.net_cashflow),
        ):
            _write(sheet, row, _metrics_row(name, values), formats=_METRIC_FORMATS)
            row += 1


def _periods_text(periods: Sequence[int]) -> str:
    """Перечень месяцев среза: у диапазона это его состав, у года — «—» (срез годовой)."""
    return ", ".join(_period_text(item) for item in periods) if periods else "—"


def _period_text(period_id: int | None) -> str:
    if period_id is None:
        return "—"
    year, month = divmod(period_id, 100)
    return f"{year:04d}-{month:02d}"


def _confirmed_text(value: bool | None) -> str:
    if value is None:
        return "—"
    return "да" if value else "нет"


def _plan_fact_sheet(book: Workbook, result: DashboardCalculations) -> None:
    sheet = book.create_sheet(SHEET_PLAN_FACT)
    _widths(sheet, (16, 34, 18, 18, 18, 14, 14))
    _header(
        sheet,
        1,
        (
            "Уровень",
            "Наименование",
            "Факт",
            "План",
            "Отклонение, ₽",
            "Отклонение, %",
            "Выполнение, %",
        ),
    )
    row = 2
    for group in result.plan_fact.groups:
        _write(
            sheet,
            row,
            ("Группа", *_metrics_row(group.name, group.metrics)),
            formats=(None, *_METRIC_FORMATS),
        )
        row += 1
        for category in group.categories:
            _write(
                sheet,
                row,
                ("Категория", *_metrics_row(category.name, category.metrics)),
                formats=(None, *_METRIC_FORMATS),
            )
            row += 1


def _ref_text(ref: PeriodRef | None) -> str:
    """Период сравнения: `2026-08` для месяца, `2026-Q3` для квартала."""
    if ref is None:
        return "—"
    if ref.quarter is not None and ref.periods:
        return f"{ref.periods[0] // 100:04d}-Q{ref.quarter}"
    return _period_text(ref.period_id)


_BASIS_TEXT: Final = {
    "PREVIOUS": "предыдущий период (по умолчанию)",
    "SELECTED": "выбран пользователем",
}


def _comparison_sheet(book: Workbook, result: DashboardCalculations) -> None:
    sheet = book.create_sheet(SHEET_COMPARISON)
    _widths(sheet, (34, 18, 18, 18, 14, 14))
    comparison = result.comparison
    if comparison is None:
        sheet.cell(row=1, column=1, value="Сравнение периодов не рассчитывалось").font = _TITLE_FONT
        return

    current_text = _ref_text(comparison.current)
    previous_text = _ref_text(comparison.previous)
    # Какие периоды сравниваются — всегда в файле, даже если сравнение недоступно.
    sheet.cell(row=1, column=1, value="Период A").font = _HEADER_FONT
    sheet.cell(row=1, column=2, value=current_text)
    sheet.cell(row=2, column=1, value="Период B").font = _HEADER_FONT
    sheet.cell(row=2, column=2, value=previous_text)
    sheet.cell(row=3, column=1, value="База сравнения").font = _HEADER_FONT
    sheet.cell(row=3, column=2, value=_BASIS_TEXT.get(comparison.basis, comparison.basis))

    if not comparison.available:
        sheet.cell(row=5, column=1, value="Сравнение периодов недоступно").font = _TITLE_FONT
        sheet.cell(row=6, column=1, value="Причина")
        sheet.cell(row=6, column=2, value=_sanitize_formula_value(comparison.reason or "—"))
        return

    _header(
        sheet,
        5,
        (
            "Показатель",
            f"A ({current_text})",
            f"B ({previous_text})",
            "Изменение A − B, ₽",
            "Изменение, %",
            "Направление",
        ),
    )
    row = 6
    for item in (*comparison.totals, *comparison.groups):
        _write(
            sheet,
            row,
            (
                item.name,
                item.current,
                item.previous,
                item.delta,
                _pct(item.delta_pct, item.delta_pct_reason),
                item.direction,
            ),
            formats=(None, MONEY_FORMAT, MONEY_FORMAT, MONEY_FORMAT, PERCENT_FORMAT, None),
        )
        row += 1


def _driver_rows(sheet: Worksheet, row: int, title: str, value: DriverSet) -> int:
    sheet.cell(row=row, column=1, value=title).font = _TITLE_FONT
    row += 1
    if not value.available:
        sheet.cell(row=row, column=1, value="Недоступно")
        sheet.cell(row=row, column=2, value=_sanitize_formula_value(value.reason or "—"))
        return row + 2
    sheet.cell(row=row, column=1, value="Итого").font = _HEADER_FONT
    cell = sheet.cell(row=row, column=2, value=value.total)
    cell.number_format = MONEY_FORMAT
    sheet.cell(row=row, column=3, value="Разложено").font = _HEADER_FONT
    sheet.cell(row=row, column=4, value=value.attributed).number_format = MONEY_FORMAT
    sheet.cell(row=row, column=5, value="Без плана").font = _HEADER_FONT
    sheet.cell(row=row, column=6, value=value.unattributed).number_format = MONEY_FORMAT
    row += 2
    _header(sheet, row, ("Группа", "Категория", "Тип", "База", "Текущее", "Вклад, ₽", "Доля, %"))
    row += 1
    for item in value.items:
        _write(
            sheet,
            row,
            (
                item.group_name,
                item.category_name or "—",
                "доход" if item.kind == "income" else "расход",
                item.base,
                item.current,
                item.contribution,
                item.share_pct,
            ),
            formats=(None, None, None, MONEY_FORMAT, MONEY_FORMAT, MONEY_FORMAT, PERCENT_FORMAT),
        )
        row += 1
    return row + 1


def _drivers_sheet(book: Workbook, result: DashboardCalculations) -> None:
    sheet = book.create_sheet(SHEET_DRIVERS)
    _widths(sheet, (26, 34, 14, 18, 18, 18, 14))
    drivers = result.drivers
    if drivers is None:
        sheet.cell(row=1, column=1, value="Драйверы не рассчитывались")
        return
    row = _driver_rows(sheet, 1, "Отклонение от плана", drivers.variance)
    comparison = result.comparison
    base = "—" if comparison is None else _ref_text(comparison.previous)
    _driver_rows(sheet, row, f"Изменение к периоду B ({base})", drivers.comparison)


def _detail_sheet(book: Workbook, details: FactDetails | None) -> None:
    sheet = book.create_sheet(SHEET_DETAIL)
    _widths(sheet, (12, 14, 22, 34, 16, 18, 26, 40))
    if details is None or not details.rows:
        sheet.cell(row=1, column=1, value="Строк факта за выбранный период нет")
        return
    _header(
        sheet,
        1,
        ("Период", "Дата", "Группа", "Категория", "Площадка", "Сумма, ₽", "Источник", "Описание"),
    )
    row = 2
    for item in details.rows:
        _write(
            sheet,
            row,
            (
                _period_text(item.period_id),
                item.operation_date,
                item.group_name,
                item.category_name,
                item.site_name or "—",
                item.amount,
                item.source_ref or "—",
                item.description or "",
            ),
            formats=(None, DATE_FORMAT, None, None, None, MONEY_FORMAT, None, None),
        )
        row += 1
    if details.total_rows > len(details.rows):
        sheet.cell(
            row=row + 1,
            column=1,
            value=f"Показано {len(details.rows)} из {details.total_rows} строк",
        )


def workbook_bytes(result: DashboardCalculations, details: FactDetails | None = None) -> bytes:
    """XLSX текущего среза: сводка, план-факт, сравнение, драйверы, детализация."""
    book = Workbook()
    _summary_sheet(book, result)
    _plan_fact_sheet(book, result)
    _comparison_sheet(book, result)
    _drivers_sheet(book, result)
    _detail_sheet(book, details)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def export_totals(result: DashboardCalculations) -> dict[str, Decimal | None]:
    """Итоги среза — используются тестами как независимая проверка содержимого файла."""
    return {
        "income_fact": result.finance.total_income.fact,
        "expenses_fact": result.finance.total_expenses.fact,
        "net_fact": result.finance.net_cashflow.fact,
    }


__all__ = [
    "MODE_MONTH",
    "MODE_QUARTER",
    "XLSX_MEDIA_TYPE",
    "export_totals",
    "file_name",
    "period_label",
    "workbook_bytes",
]
