# Modified for the Nova BI demo edition. See NOTICE.
"""Выгрузка лимитов и ГГЭ года в XLSX (фаза 2.3C3/2.3D).

Файл раскладывает по листам ровно то, что отдаёт `GET /api/v1/limits` (те же DTO одного
снимка данных), и ничего не пересчитывает. Правила выгрузки Dashboard (`export.py`) сохраняются:

* отсутствие данных — пустая ячейка, никогда не ноль (D45); ноль — настоящее значение;
* официальные (цепочка закрытых месяцев) и предварительные (с открытыми месяцами) показатели —
  в разных столбцах с явной подписью; предварительные официальные не подменяют;
* статусы и причины «нет данных» подписаны словами, а не только кодом;
* итоговой строки по всем статьям нет: сумма статей листа — не бюджет проекта (D121);
* суммы — числовые ячейки (XLSX хранит их как двоичные числа двойной точности), формул нет;
  время формирования в файл не пишется, поэтому деловое содержимое одинаково для одного и того
  же ответа API.
"""

from collections.abc import Sequence
from datetime import date
from io import BytesIO
from typing import Any, Final

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet

from app.services.calculations.dto import (
    GgeGroupResult,
    GgeMeasures,
    LimitArticleResult,
    LimitMeasures,
    LimitsMetadata,
    LimitsReport,
)
from app.services.calculations.export import (
    DATE_FORMAT,
    MONEY_FORMAT,
    PERCENT_FORMAT,
    _header,
    _widths,
    _write,
)

SHEET_ARTICLES: Final = "Лимиты по статьям"
SHEET_GGE: Final = "Лимиты ГГЭ"
SHEET_META: Final = "Метаданные"

STATUS_TEXT: Final = {
    "WITHIN_LIMIT": "В лимите",
    "EXCEEDED": "Превышение",
    "NO_DATA": "Нет данных",
}
REASON_TEXT: Final = {
    "NO_LIMITS_INPUT": "лимиты года не загружены",
    "NOT_IN_LIMITS_INPUT": "статьи нет в загрузке лимитов",
    "NO_BUDGET": "бюджет не задан",
    "ZERO_BUDGET": "бюджет равен нулю",
    "NO_CONFIRMED_MAPPING": "нет подтверждённого сопоставления с категориями",
    "NO_FACT_PERIODS": "нет месяцев с фактом",
    "NO_HISTORICAL_ACTUAL": "исторический факт не задан",
    "NO_GGE_LIMIT": "лимит ГГЭ не задан",
    "EMPTY_GROUP": "в группе нет статей",
    "MEMBER_NO_DATA": "нет данных по части статей группы",
}
SECTION_TEXT: Final = {
    "PERSONNEL": "Персонал",
    "TMC": "ТМЦ",
    "SUBCONTRACT": "Субподряд",
    "OTHER": "Прочее",
}
FLAG_TEXT: Final = {
    "HISTORICAL_DATE_MISSING": "дата исторического факта не задана",
    "HISTORICAL_DATE_NOT_MONTH_BOUNDARY": "дата исторического факта не на границе месяца",
}

OFFICIAL: Final = "офиц."
PRELIMINARY: Final = "предв."


def file_name(meta: LimitsMetadata) -> str:
    """Имя файла по соглашению выгрузок: `nova-bi-limits-2026.xlsx`."""
    return f"nova-bi-limits-{meta.year}.xlsx"


def _period_text(period_id: int | None) -> str | None:
    if period_id is None:
        return None
    year, month = divmod(period_id, 100)
    return f"{month:02d}.{year}"


def _periods_text(periods: Sequence[int]) -> str | None:
    return ", ".join(text for text in (_period_text(period) for period in periods) if text) or None


def _yes_no(value: bool | None) -> str | None:
    """Да/нет; `None` — показатель не определён (у статуса «нет данных»)."""
    if value is None:
        return None
    return "да" if value else "нет"


def _status(status: str) -> str:
    return STATUS_TEXT.get(status, status)


def _reason(reason: str | None) -> str | None:
    return None if reason is None else REASON_TEXT.get(reason, reason)


def _article_measures(measures: LimitMeasures) -> tuple[Any, ...]:
    return (
        measures.current_actual,
        measures.accumulated,
        measures.remaining,
        measures.remaining_pct,
        measures.utilization_pct,
        measures.exceedance_pct,
        _status(measures.status),
        _reason(measures.status_reason),
        _yes_no(measures.warning),
    )


_ARTICLE_MEASURE_TITLES: Final = (
    "Факт года",
    "Накоплено",
    "Остаток",
    "Остаток, %",
    "Использовано, %",
    "Превышение, %",
    "Статус",
    "Причина «нет данных»",
    "Остаток меньше 10 %",
)
_ARTICLE_MEASURE_FORMATS: Final = (
    MONEY_FORMAT,
    MONEY_FORMAT,
    MONEY_FORMAT,
    PERCENT_FORMAT,
    PERCENT_FORMAT,
    PERCENT_FORMAT,
    None,
    None,
    None,
)


def _article_row(article: LimitArticleResult) -> tuple[Any, ...]:
    return (
        article.code,
        article.name,
        SECTION_TEXT.get(article.section, article.section),
        article.gge_group_code,
        article.budget,
        article.historical_actual,
        article.historical_actual_date,
        *_article_measures(article.official),
        *_article_measures(article.preliminary),
        article.note,
        "; ".join(FLAG_TEXT.get(flag, flag) for flag in article.flags) or None,
    )


def _title(sheet: Worksheet, text: str, note: str) -> None:
    sheet.cell(row=1, column=1, value=text).font = Font(bold=True, size=12)
    sheet.cell(row=2, column=1, value=note)


def _articles_sheet(book: Workbook, report: LimitsReport) -> None:
    sheet = book.active
    assert sheet is not None
    sheet.title = SHEET_ARTICLES
    _title(
        sheet,
        f"Лимиты по статьям, {report.meta.year}",
        "Официально — только непрерывная цепочка закрытых месяцев; предварительно — закрытые и "
        "открытые месяцы. Пустая ячейка — данных нет, а не ноль. Итога по всем статьям нет.",
    )
    titles = (
        "Код",
        "Статья",
        "Раздел",
        "Группа ГГЭ",
        "Бюджет",
        "Исторический факт",
        "Дата исторического факта",
        *(f"{title} ({OFFICIAL})" for title in _ARTICLE_MEASURE_TITLES),
        *(f"{title} ({PRELIMINARY})" for title in _ARTICLE_MEASURE_TITLES),
        "Примечание",
        "Признаки даты",
    )
    formats = (
        None,
        None,
        None,
        None,
        MONEY_FORMAT,
        MONEY_FORMAT,
        DATE_FORMAT,
        *_ARTICLE_MEASURE_FORMATS,
        *_ARTICLE_MEASURE_FORMATS,
        None,
        None,
    )
    _header(sheet, 4, titles)
    for offset, article in enumerate(report.articles):
        _write(sheet, 5 + offset, _article_row(article), formats=formats)
    _widths(sheet, (20, 36, 14, 20, 18, 18, 14, *([16] * 18), 30, 30))
    sheet.freeze_panes = "C5"


def _gge_measures(measures: GgeMeasures) -> tuple[Any, ...]:
    return (
        measures.current_actual,
        measures.accumulated,
        measures.remaining,
        measures.utilization_pct,
        measures.exceedance_pct,
        _status(measures.status),
        _reason(measures.status_reason),
        ", ".join(measures.missing_members) or None,
    )


_GGE_MEASURE_TITLES: Final = (
    "Факт года",
    "Накоплено",
    "Остаток",
    "Использовано, %",
    "Превышение, %",
    "Статус",
    "Причина «нет данных»",
    "Статьи без данных",
)
_GGE_MEASURE_FORMATS: Final = (
    MONEY_FORMAT,
    MONEY_FORMAT,
    MONEY_FORMAT,
    PERCENT_FORMAT,
    PERCENT_FORMAT,
    None,
    None,
    None,
)


def _gge_row(group: GgeGroupResult) -> tuple[Any, ...]:
    return (
        group.code,
        group.name,
        ", ".join(group.members) or None,
        group.limit,
        group.adjustment,
        group.adjustment_note,
        *_gge_measures(group.official),
        *_gge_measures(group.preliminary),
    )


def _gge_sheet(book: Workbook, report: LimitsReport) -> None:
    sheet = book.create_sheet(SHEET_GGE)
    _title(
        sheet,
        f"Лимиты ГГЭ, {report.meta.year}",
        "Лимит ГГЭ — итоговое значение загрузки, уже с корректировкой источника; корректировка "
        "показана справочно и повторно не вычитается. Группа без данных хотя бы по одной статье "
        "— «нет данных».",
    )
    titles = (
        "Код",
        "Группа ГГЭ",
        "Статьи группы",
        "Лимит ГГЭ (итоговый)",
        "Корректировка (справочно)",
        "Комментарий к корректировке",
        *(f"{title} ({OFFICIAL})" for title in _GGE_MEASURE_TITLES),
        *(f"{title} ({PRELIMINARY})" for title in _GGE_MEASURE_TITLES),
    )
    formats = (
        None,
        None,
        None,
        MONEY_FORMAT,
        MONEY_FORMAT,
        None,
        *_GGE_MEASURE_FORMATS,
        *_GGE_MEASURE_FORMATS,
    )
    _header(sheet, 4, titles)
    for offset, group in enumerate(report.gge_groups):
        _write(sheet, 5 + offset, _gge_row(group), formats=formats)
    _widths(sheet, (20, 34, 40, 18, 18, 36, *([16] * 16)))
    sheet.freeze_panes = "C5"


def _meta_sheet(book: Workbook, meta: LimitsMetadata) -> None:
    sheet = book.create_sheet(SHEET_META)
    rows: tuple[tuple[str, Any], ...] = (
        ("Год", meta.year),
        (
            "Дата актуальности BI",
            _period_text(meta.as_of_period) or "не задана: показан год целиком",
        ),
        ("Лимиты года загружены", _yes_no(meta.available)),
        ("Причина", _reason(meta.reason)),
        ("Загрузка входных значений", meta.limits_input_batch_id),
        ("Версия загрузки", meta.limits_input_version_no),
        ("Дата актуальности файла загрузки", meta.limits_as_of_date),
        ("Дата исторического факта", meta.historical_actual_date),
        ("Официальный факт по", _period_text(meta.official_actual_through)),
        ("Официальные месяцы", _periods_text(meta.official_periods)),
        ("Предварительный факт по", _period_text(meta.preliminary_actual_through)),
        ("Предварительные месяцы", _periods_text(meta.preliminary_periods)),
        (
            "Источник факта",
            "текущая активная версия финансового факта по подтверждённому сопоставлению статей "
            "с категориями (D114); снимок факта лимитов не используется",
        ),
        (
            "Качество факта",
            "факт не исправляется при расчёте лимитов: если исходная книга обновлена, а новая "
            "версия финансового факта не загружена, значения могут отличаться от книги",
        ),
        (
            "Допущение",
            "аренда офиса и склада входит в группу «Накладные расходы» (D115); СМР и аренда "
            "лесов в группы ГГЭ не входят",
        ),
        ("Итог по всем статьям", "не выводится: сумма статей не является бюджетом проекта"),
    )
    _header(sheet, 1, ("Параметр", "Значение"))
    for offset, (name, value) in enumerate(rows, start=2):
        _write(
            sheet,
            offset,
            (name, value),
            formats=(None, DATE_FORMAT if isinstance(value, date) else None),
        )
    _widths(sheet, (38, 110))


def workbook_bytes(report: LimitsReport) -> bytes:
    """XLSX лимитов года: статьи, группы ГГЭ и метаданные."""
    book = Workbook()
    _articles_sheet(book, report)
    _gge_sheet(book, report)
    _meta_sheet(book, report.meta)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()
