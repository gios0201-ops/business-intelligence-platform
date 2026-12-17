# Modified for the Nova BI demo edition. See NOTICE.
"""Выгрузка «Справки» в XLSX (2.5E, D143).

Файл раскладывает по листу ровно то, что отдаёт `GET /api/v1/reference`: те же суммы, те же
доли, тот же снимок данных. Своей арифметики у выгрузки нет — ни одной доли она не считает
заново, поэтому число в Excel не может разойтись с числом на экране.

Правила выгрузки сохраняются те же, что у Dashboard (`export.py`):

* отсутствие данных — пустая ячейка, никогда не ноль (D45);
* состав полный: выгружаются все группы и все статьи с фактом, без «топ-N»;
* суммы и доли — числовые ячейки (`Decimal`), формул в файле нет;
* текст, начинающийся со служебных символов Excel, обезвреживается (CWE-1236) — это делает
  общий писатель ячеек `export._write`.

Время формирования записывается в файл: Справка — документ «на момент», и по нему видно,
когда срез был получен.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from io import BytesIO
from typing import Any, Final

from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from app.services.calculations.dto import ReferenceCalculations, ReferenceSection
from app.services.calculations.export import (
    MONEY_FORMAT,
    PERCENT_FORMAT,
    _header,
    _widths,
    _write,
    period_label_of,
)
from app.services.calculations.serialization import period as period_text

SHEET_REFERENCE: Final = "Справка"

LEVEL_TOTAL: Final = "Итого"
LEVEL_GROUP: Final = "Группа"
LEVEL_ITEM: Final = "Статья"

SECTION_TITLES: Final = {"INCOME": "Доходы", "EXPENSES": "Расходы"}

_COLUMNS: Final = ("Раздел", "Уровень", "Код", "Наименование", "Сумма, ₽", "Доля, %")
_FORMATS: Final = (None, None, None, None, MONEY_FORMAT, PERCENT_FORMAT)


def period_label(result: ReferenceCalculations) -> str:
    return period_label_of(
        year=result.year,
        month=result.month,
        quarter=result.quarter,
        period_range=result.period_range,
    )


def file_name(result: ReferenceCalculations) -> str:
    return f"nova-bi-reference-{period_label(result)}.xlsx"


def _periods_text(periods: Sequence[int]) -> str | None:
    return ", ".join(period_text(item) or "" for item in periods) if periods else None


def _section_rows(section: ReferenceSection) -> list[tuple[Any, ...]]:
    title = SECTION_TITLES[section.kind]
    rows: list[tuple[Any, ...]] = [
        (title, LEVEL_TOTAL, None, f"{title} — итого", section.total, None)
    ]
    for group in section.groups:
        rows.append((title, LEVEL_GROUP, group.code, group.name, group.amount, group.share_pct))
        for item in group.items:
            rows.append((title, LEVEL_ITEM, item.code, item.name, item.amount, item.share_pct))
    return rows


def _sheet(book: Workbook, result: ReferenceCalculations) -> Worksheet:
    sheet = book.active
    sheet.title = SHEET_REFERENCE
    _widths(sheet, (14, 10, 22, 52, 20, 12))
    meta = result.finance.metadata

    rows: list[tuple[str, Any]] = [
        ("Период", period_label(result)),
        ("Режим", meta.mode),
        ("Месяцы среза", _periods_text(meta.periods)),
        ("Статус периода", meta.period_status or "—"),
        ("Предварительные данные", "да" if meta.preliminary else "нет"),
        ("Факт закрыт по", period_text(meta.fact_through_period) or "—"),
        ("Доля считается от", "итога своего раздела: расходы — от расходов, доходы — от доходов"),
        ("Выгружено (UTC)", datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")),
    ]
    row = 1
    for title, value in rows:
        _write(sheet, row, (title, value, None, None, None, None), formats=(None,) * 6)
        row += 1

    row += 1
    _header(sheet, row, _COLUMNS)
    row += 1
    for section in (result.income, result.expenses):
        for values in _section_rows(section):
            _write(sheet, row, values, formats=_FORMATS)
            row += 1
    return sheet


def workbook_bytes(result: ReferenceCalculations) -> bytes:
    """XLSX-файл Справки: один лист с полным составом доходов и расходов."""
    book = Workbook()
    _sheet(book, result)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()
