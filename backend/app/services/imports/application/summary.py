"""Сводка загрузки для предпросмотра перед применением (этап 11, D80).

До применения данных в таблицах фактов нет, а Dashboard показывает только активные версии,
поэтому сводка строится из нормализованных записей того же разбора, по которому батч
получил статус. Хранится она рядом с оригиналом файла (`preview-summary.json`) — так же, как
отчёт миграции (D41): это производный неизменяемый артефакт файла, а не второй источник
данных. Строки файла целиком не сохраняются и не отдаются — только агрегаты.

Деньги — рубли `Decimal`, в JSON — строки с двумя знаками и тем же округлением, что в API (D48).

У `LIMITS_INPUT` v2 сводка несёт ещё блок `limits`: статьи и лимиты ГГЭ файла по одной строке
(D117). Блок необязательный — сводки других наборов и более ранние файлы читаются как прежде.
Факт лимитов в сводке не считается: это отдельный расчёт (D114).
"""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Literal, cast

from app.services.calculations.serialization import money as money_string
from app.services.imports.references import ReferenceData, ReferenceSet
from app.services.imports.templates.records import (
    FinanceFactRecord,
    GgeLimitInputRecord,
    HeadcountRecord,
    ImportRecord,
    LimitActualSnapshotRecord,
    LimitInputRecord,
    OpeningBalanceRecord,
    PlanFinanceRecord,
)

SUMMARY_FILE_NAME: Final = "preview-summary.json"
SUMMARY_FORMAT_VERSION: Final = 1

# Чем являются строки сводки и что в них суммируется: подписи колонок строит интерфейс.
Dimension = Literal["GROUP", "PERSONNEL_GROUP", "SITE", "LIMIT_ARTICLE"]
Measure = Literal["AMOUNT", "BUDGET", "ACTUAL_YEAR"]

_SHAPES: Final[dict[str, tuple[Dimension, Measure | None]]] = {
    "FIN_FACT": ("GROUP", "AMOUNT"),
    "FIN_PLAN": ("GROUP", "AMOUNT"),
    "HEADCOUNT_PLAN": ("PERSONNEL_GROUP", None),
    "HEADCOUNT_FACT": ("PERSONNEL_GROUP", None),
    "OPENING_BALANCE": ("SITE", "AMOUNT"),
    "LIMITS_INPUT": ("LIMIT_ARTICLE", "BUDGET"),
    "LIMITS_ACTUAL_SNAPSHOT": ("LIMIT_ARTICLE", "ACTUAL_YEAR"),
}


class SummaryFormatError(ValueError):
    """Файл сводки повреждён или записан другой версией формата."""


@dataclass(frozen=True, slots=True)
class SummaryLine:
    """Строка сводки: группа, группа персонала, площадка или статья лимита.

    `label = None` — значение без справочной привязки (остаток без площадки).
    `values` — число строк файла (для численности — предоставленных значений).
    """

    label: str | None
    amount_rub: Decimal | None
    values: int


@dataclass(frozen=True, slots=True)
class LimitArticlePreview:
    """Статья файла лимитов: введённые значения и маппинг на категории на дату актуальности."""

    code: str
    name: str
    section: str | None
    gge_group: str | None
    budget_rub: Decimal | None
    historical_actual_rub: Decimal | None
    historical_actual_as_of: date | None
    note: str | None
    mapping_status: str
    categories: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GgeGroupPreview:
    """Лимит ГГЭ группы файла и статьи, которые он покрывает по справочнику (D115)."""

    code: str
    name: str
    limit_rub: Decimal
    adjustment_rub: Decimal | None
    adjustment_note: str | None
    members: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LimitsPreview:
    as_of_date: date | None
    articles: tuple[LimitArticlePreview, ...]
    gge_groups: tuple[GgeGroupPreview, ...]
    # Сумма заданных бюджетов статей файла; None — ни одного бюджета (не ноль).
    budget_total_rub: Decimal | None


@dataclass(frozen=True, slots=True)
class ImportSummary:
    dimension: Dimension
    # None — значения не суммируются (численность): показывается только их число.
    measure: Measure | None
    periods: tuple[int, ...]
    total_amount_rub: Decimal | None
    lines: tuple[SummaryLine, ...]
    as_of_dates: tuple[date, ...] = ()
    # Численность: значения, которые не предоставлены (NULL ≠ 0).
    empty_values: int = 0
    limits: LimitsPreview | None = None


class _Accumulator:
    """Суммы и счётчики по ключу в порядке справочника."""

    def __init__(self) -> None:
        self.amounts: dict[int | None, Decimal] = {}
        self.counts: dict[int | None, int] = {}

    def add(self, key: int | None, amount: Decimal | None) -> None:
        self.counts[key] = self.counts.get(key, 0) + 1
        if amount is not None:
            self.amounts[key] = self.amounts.get(key, Decimal(0)) + amount

    def lines(self, reference: ReferenceSet, *, with_amounts: bool = True) -> list[SummaryLine]:
        order = {item.id: index for index, item in enumerate(reference.items)}

        def sort_key(key: int | None) -> tuple[int, int]:
            # Значение без привязки к справочнику идёт первым.
            return (-1, 0) if key is None else (order.get(key, len(order)), key)

        result = []
        for key in sorted(self.counts, key=sort_key):
            item = None if key is None else reference.by_id(key)
            result.append(
                SummaryLine(
                    label=None if item is None else item.name,
                    amount_rub=self.amounts.get(key) if with_amounts else None,
                    values=self.counts[key],
                )
            )
        return result


def _total(lines: Sequence[SummaryLine]) -> Decimal | None:
    amounts = [line.amount_rub for line in lines if line.amount_rub is not None]
    return sum(amounts, Decimal(0)) if amounts else None


def _limits_preview(records: Sequence[ImportRecord], references: ReferenceData) -> LimitsPreview:
    articles = [record for record in records if isinstance(record, LimitInputRecord)]
    gge_limits = [record for record in records if isinstance(record, GgeLimitInputRecord)]
    as_of_date = articles[0].as_of_date if articles else None
    order = {item.id: index for index, item in enumerate(references.limit_articles.items)}
    group_order = {item.id: index for index, item in enumerate(references.gge_groups.items)}

    article_lines = []
    for record in sorted(articles, key=lambda item: order.get(item.limit_article_id, len(order))):
        article = references.limit_articles.by_id(record.limit_article_id)
        if article is None:
            continue
        group = (
            None
            if article.gge_group_id is None
            else references.gge_groups.by_id(article.gge_group_id)
        )
        # Маппинг — на дату актуальности файла v2, иначе на конец года загрузки (D145).
        moment = record.as_of_date if record.as_of_date is not None else date(record.year, 12, 31)
        status, mapping = references.limit_mapping(article.id, moment)
        article_lines.append(
            LimitArticlePreview(
                code=article.code,
                name=article.name,
                section=article.section,
                gge_group=None if group is None else group.name,
                budget_rub=record.budget_rub,
                historical_actual_rub=record.historical_actual_rub,
                historical_actual_as_of=record.historical_actual_as_of,
                note=record.note,
                mapping_status=status,
                categories=tuple(item.category_name for item in mapping),
            )
        )

    group_lines = []
    for gge_rec in sorted(gge_limits, key=lambda item: group_order.get(item.gge_group_id, 0)):
        group = references.gge_groups.by_id(gge_rec.gge_group_id)
        if group is None:
            continue
        group_lines.append(
            GgeGroupPreview(
                code=group.code,
                name=group.name,
                limit_rub=gge_rec.gge_current_limit_rub,
                adjustment_rub=gge_rec.adjustment_rub,
                adjustment_note=gge_rec.adjustment_note,
                members=tuple(
                    item.name
                    for item in references.limit_articles.active_items
                    if item.gge_group_id == group.id
                ),
            )
        )

    budgets = [record.budget_rub for record in articles if record.budget_rub is not None]
    return LimitsPreview(
        as_of_date=as_of_date,
        articles=tuple(article_lines),
        gge_groups=tuple(group_lines),
        budget_total_rub=sum(budgets, Decimal(0)) if budgets else None,
    )


def build_summary(
    dataset_type: str,
    records: Sequence[ImportRecord],
    references: ReferenceData,
    periods: Sequence[int],
) -> ImportSummary:
    """Агрегаты по нормализованным записям одного набора данных."""
    if dataset_type not in _SHAPES:
        raise ValueError(f"неизвестный набор данных: {dataset_type}")
    dimension, measure = _SHAPES[dataset_type]
    accumulator = _Accumulator()
    as_of_dates: set[date] = set()
    empty_values = 0

    for record in records:
        match record:
            case FinanceFactRecord():
                category = references.categories.by_id(record.category_id)
                accumulator.add(None if category is None else category.group_id, record.amount_rub)
            case PlanFinanceRecord():
                accumulator.add(record.group_id, record.amount_rub)
            case HeadcountRecord():
                if record.value is None:
                    empty_values += 1
                else:
                    accumulator.add(record.personnel_group_id, None)
            case OpeningBalanceRecord():
                accumulator.add(record.site_id, record.amount_rub)
            case LimitInputRecord():
                # У шаблона v3 даты актуальности нет: сводка её просто не показывает.
                if record.as_of_date is not None:
                    as_of_dates.add(record.as_of_date)
                accumulator.add(record.limit_article_id, record.budget_rub)
            case LimitActualSnapshotRecord():
                as_of_dates.add(record.as_of_date)
                accumulator.add(record.limit_article_id, record.actual_year_rub)

    limits = _limits_preview(records, references) if dataset_type == "LIMITS_INPUT" else None
    reference: ReferenceSet = {
        "GROUP": references.groups,
        "PERSONNEL_GROUP": references.personnel_groups,
        "SITE": references.sites,
        "LIMIT_ARTICLE": references.limit_articles,
    }[dimension]
    with_amounts = measure is not None
    lines = accumulator.lines(reference, with_amounts=with_amounts)
    return ImportSummary(
        dimension=dimension,
        measure=measure,
        periods=tuple(sorted(periods)),
        total_amount_rub=_total(lines) if with_amounts else None,
        lines=tuple(lines),
        as_of_dates=tuple(sorted(as_of_dates)),
        empty_values=empty_values,
        limits=limits,
    )


def _limits_json(limits: LimitsPreview | None) -> dict[str, object] | None:
    if limits is None:
        return None
    return {
        "as_of_date": None if limits.as_of_date is None else limits.as_of_date.isoformat(),
        "budget_total_rub": money_string(limits.budget_total_rub),
        "articles": [
            {
                "code": line.code,
                "name": line.name,
                "section": line.section,
                "gge_group": line.gge_group,
                "budget_rub": money_string(line.budget_rub),
                "historical_actual_rub": money_string(line.historical_actual_rub),
                "historical_actual_as_of": (
                    None
                    if line.historical_actual_as_of is None
                    else line.historical_actual_as_of.isoformat()
                ),
                "note": line.note,
                "mapping_status": line.mapping_status,
                "categories": list(line.categories),
            }
            for line in limits.articles
        ],
        "gge_groups": [
            {
                "code": line.code,
                "name": line.name,
                "limit_rub": money_string(line.limit_rub),
                "adjustment_rub": money_string(line.adjustment_rub),
                "adjustment_note": line.adjustment_note,
                "members": list(line.members),
            }
            for line in limits.gge_groups
        ],
    }


def _optional_date(value: object) -> date | None:
    return None if value is None else date.fromisoformat(str(value))


def _optional_text(value: object) -> str | None:
    return None if value is None else str(value)


def _limits_from_json(
    document: object, money: Callable[[object], Decimal | None]
) -> LimitsPreview | None:
    if document is None:
        return None
    if not isinstance(document, dict):
        raise SummaryFormatError("блок лимитов сводки повреждён")

    def required_money(value: object) -> Decimal:
        amount = money(value)
        if amount is None:
            raise SummaryFormatError("в блоке лимитов нет суммы лимита ГГЭ")
        return amount

    return LimitsPreview(
        as_of_date=_optional_date(document["as_of_date"]),
        budget_total_rub=money(document["budget_total_rub"]),
        articles=tuple(
            LimitArticlePreview(
                code=str(line["code"]),
                name=str(line["name"]),
                section=_optional_text(line["section"]),
                gge_group=_optional_text(line["gge_group"]),
                budget_rub=money(line["budget_rub"]),
                historical_actual_rub=money(line["historical_actual_rub"]),
                historical_actual_as_of=_optional_date(line["historical_actual_as_of"]),
                note=_optional_text(line["note"]),
                mapping_status=str(line["mapping_status"]),
                categories=tuple(str(item) for item in line["categories"]),
            )
            for line in document["articles"]
        ),
        gge_groups=tuple(
            GgeGroupPreview(
                code=str(line["code"]),
                name=str(line["name"]),
                limit_rub=required_money(line["limit_rub"]),
                adjustment_rub=money(line["adjustment_rub"]),
                adjustment_note=_optional_text(line["adjustment_note"]),
                members=tuple(str(item) for item in line["members"]),
            )
            for line in document["gge_groups"]
        ),
    )


def to_json(summary: ImportSummary) -> bytes:
    document = {
        "format_version": SUMMARY_FORMAT_VERSION,
        "dimension": summary.dimension,
        "measure": summary.measure,
        "periods": list(summary.periods),
        "total_amount_rub": money_string(summary.total_amount_rub),
        "lines": [
            {
                "label": line.label,
                "amount_rub": money_string(line.amount_rub),
                "values": line.values,
            }
            for line in summary.lines
        ],
        "as_of_dates": [value.isoformat() for value in summary.as_of_dates],
        "empty_values": summary.empty_values,
        "limits": _limits_json(summary.limits),
    }
    return json.dumps(document, ensure_ascii=False, sort_keys=True).encode("utf-8")


def from_json(payload: bytes) -> ImportSummary:
    try:
        document = json.loads(payload.decode("utf-8"))
        if document.get("format_version") != SUMMARY_FORMAT_VERSION:
            raise SummaryFormatError("неизвестная версия формата сводки")

        def money(value: object) -> Decimal | None:
            return None if value is None else Decimal(str(value))

        dimension = document["dimension"]
        measure = document["measure"]
        if dimension not in {shape[0] for shape in _SHAPES.values()} or measure not in {
            shape[1] for shape in _SHAPES.values()
        }:
            raise SummaryFormatError("неизвестная структура сводки")
        return ImportSummary(
            dimension=cast(Dimension, dimension),
            measure=cast(Measure | None, measure),
            periods=tuple(int(value) for value in document["periods"]),
            total_amount_rub=money(document["total_amount_rub"]),
            lines=tuple(
                SummaryLine(
                    label=None if line["label"] is None else str(line["label"]),
                    amount_rub=money(line["amount_rub"]),
                    values=int(line["values"]),
                )
                for line in document["lines"]
            ),
            as_of_dates=tuple(date.fromisoformat(value) for value in document["as_of_dates"]),
            empty_values=int(document["empty_values"]),
            # Ключ появился в фазе 2.3B: у ранее сохранённых сводок его нет.
            limits=_limits_from_json(document.get("limits"), money),
        )
    except SummaryFormatError:
        raise
    except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as exc:
        raise SummaryFormatError("файл сводки повреждён") from exc
