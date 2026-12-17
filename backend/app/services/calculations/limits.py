"""Лимиты и ГГЭ (фаза 2.3C): контекст года, сводка, детализация статьи и группы ГГЭ.

Источник факта — активная версия `FIN_FACT` по подтверждённому маппингу (D114);
`LIMITS_ACTUAL_SNAPSHOT` не читается. Входные значения — активная загрузка `LIMITS_INPUT`
года (D117, D118). Формулы — `limit_rules.py`.

Контекст лимитов лёгкий: календарь со статусами `FIN_FACT`, снимок активных версий (D47) —
теми же функциями, что `CalculationContext`, — справочники лимитов, маппинг, входные значения
и один агрегат факта по (период, категория, площадка). Все чтения — множественные запросы, без
цикла по статьям. Контекст не кешируется: смена активной версии факта или лимитов видна
следующему запросу (D47).

Проблемы данных Phase 2.3A не исправляются и не компенсируются: после смены активной версии
`FIN_FACT` результаты меняются сами.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import Connection

from app.services.calculations import limit_rules as rules
from app.services.calculations import queries
from app.services.calculations.context import (
    CalculationContext,
    actualization_of,
    verify_active_versions,
    verify_calendar,
)
from app.services.calculations.dto import (
    CategoryContribution,
    GgeGroupDetail,
    GgeGroupResult,
    LimitArticleDetail,
    LimitArticleResult,
    LimitMappingRule,
    LimitMonth,
    LimitsAvailability,
    LimitsMetadata,
    LimitsReport,
)
from app.services.calculations.errors import GgeGroupNotFoundError, LimitArticleNotFoundError
from app.services.calculations.period_context import DATASET_FIN_FACT, closed_chain
from app.services.imports.application.periods import CLOSED, OPEN

# --- доступность для Dashboard -------------------------------------------------------------


def limits_from_context(context: CalculationContext) -> LimitsAvailability:
    """Доступность лимитов года из контекста Dashboard — без запроса."""
    return context.limits


def calculate_limits(connection: Connection, *, year: int) -> LimitsAvailability:
    """Доступность лимитов года отдельным запросом, без построения контекста."""
    return queries.limits_availability(connection, year=year)


# --- контекст лимитов ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LimitsContext:
    """Согласованный снимок данных лимитов одного года."""

    year: int
    periods: tuple[int, ...]
    statuses: dict[int, str]
    input_version: queries.ActiveVersion | None
    articles: tuple[queries.LimitArticleRef, ...]
    gge_groups: tuple[queries.GgeGroupRef, ...]
    mappings: tuple[queries.LimitMappingRef, ...]
    inputs: dict[int, queries.LimitInputRow]
    gge_inputs: dict[int, queries.GgeLimitInputRow]
    #: Дата актуализации каждого месяца года (D155): та же, что видит Dashboard.
    actualization: dict[int, date | None]
    facts: dict[tuple[int, int, int | None], Decimal]
    #: Месяц, по который смотрят лимиты (`гггг`*100+`мм`); `None` — весь год (D147).
    as_of_period: int | None = None

    @property
    def official_periods(self) -> tuple[int, ...]:
        """Непрерывная цепочка `CLOSED` от января: первый незакрытый месяц её обрывает (D46)."""
        return closed_chain(self.statuses, self.periods)

    @property
    def preliminary_periods(self) -> tuple[int, ...]:
        """Все месяцы с фактом (`OPEN` и `CLOSED`); `NO_DATA` не входит и нулём не считается."""
        return tuple(period for period in self.periods if self.statuses[period] in (OPEN, CLOSED))


def build_limits_context(
    connection: Connection, *, year: int, as_of_period: int | None = None
) -> LimitsContext:
    """Читает и проверяет данные лимитов года.

    `as_of_period` — дата актуальности BI (D147): месяц, по который считается факт лимитов.
    Это параметр представления, а не свойство загруженных данных: он ничего не меняет в
    хранимых значениях и не подменяет ни дату исторического факта, ни год загрузки. Без него
    поведение прежнее — год целиком. Детализация месячная: факт лимитов помесячный, и делить
    месяц по дням было бы выдумкой.

    Raises:
        YearNotAvailableError: год не настроен в `dim_period`.
        DataStateInconsistentError: неполный календарь или указатель активности нарушает
            инварианты импорта.
    """
    calendar = queries.load_year_calendar(connection, year, (DATASET_FIN_FACT,))
    verify_calendar(calendar, year=year)
    periods = calendar.periods
    if as_of_period is not None:
        periods = tuple(period for period in periods if period <= as_of_period)
    active_versions = queries.load_active_versions(connection, periods)
    verify_active_versions(active_versions)
    input_period = queries.limits_input_period(year)
    input_version = next(
        (
            version
            for version in active_versions
            if version.dataset_type == queries.DATASET_LIMITS_INPUT
            and version.period_id == input_period
        ),
        None,
    )
    fact_pairs = tuple(
        (version.batch_id, version.period_id)
        for version in active_versions
        if version.dataset_type == DATASET_FIN_FACT and version.period_id in periods
    )
    return LimitsContext(
        year=year,
        periods=periods,
        as_of_period=as_of_period,
        statuses=calendar.statuses[DATASET_FIN_FACT],
        actualization=calendar.actualization,
        input_version=input_version,
        articles=queries.load_limit_articles(connection),
        gge_groups=queries.load_gge_groups(connection),
        mappings=queries.load_limit_mappings(connection),
        inputs=(
            queries.limit_input_rows(connection, input_version.batch_id)
            if input_version is not None
            else {}
        ),
        gge_inputs=(
            queries.gge_limit_input_rows(connection, input_version.batch_id)
            if input_version is not None
            else {}
        ),
        facts=queries.fact_by_category_site(connection, fact_pairs),
    )


# --- расчёт ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Calculation:
    """Промежуточный результат: статьи, группы и вклад категорий для детализации."""

    meta: LimitsMetadata
    articles: tuple[LimitArticleResult, ...]
    gge_groups: tuple[GgeGroupResult, ...]
    members: dict[str, tuple[str, ...]]
    contributions: rules.Contributions
    windows: dict[str, tuple[int, ...]]
    has_mapping: dict[str, bool]


def _metadata(context: LimitsContext) -> LimitsMetadata:
    version = context.input_version
    dates = {
        row.historical_actual_as_of
        for row in context.inputs.values()
        if row.historical_actual_as_of is not None
    }
    return LimitsMetadata(
        year=context.year,
        as_of_period=context.as_of_period,
        available=version is not None,
        reason=None if version is not None else queries.LIMITS_NO_INPUT_REASON,
        limits_input_batch_id=None if version is None else version.batch_id,
        limits_input_version_no=None if version is None else version.batch_version_no,
        limits_as_of_date=max(
            (row.as_of_date for row in context.inputs.values() if row.as_of_date is not None),
            default=None,
        ),
        # Общая дата, если она одна у всех статей загрузки; иначе даты — в строках статей.
        historical_actual_date=next(iter(dates)) if len(dates) == 1 else None,
        official_periods=context.official_periods,
        preliminary_periods=context.preliminary_periods,
        # Месяцы, чей факт показан на странице: по ним и считается «на какую дату» (D155).
        actualization=actualization_of(context.preliminary_periods, context.actualization),
    )


def _mapping_rules(
    rules_of_article: Sequence[queries.LimitMappingRef], periods: Sequence[int]
) -> tuple[LimitMappingRule, ...]:
    """Правила статьи, действующие хотя бы в одном месяце года, — в виде для ответа."""
    return tuple(
        LimitMappingRule(
            category_code=rule.category_code,
            category_name=rule.category_name,
            share=rule.share,
            site_code=rule.site_code,
            valid_from=rule.valid_from,
            valid_to=rule.valid_to,
        )
        for rule in rules_of_article
        if any(rules.rule_valid_in(rule, period) for period in periods)
    )


def _calculate(context: LimitsContext) -> _Calculation:
    has_input = context.input_version is not None
    included = [
        article for article in context.articles if article.is_active or article.id in context.inputs
    ]
    groups = [
        group for group in context.gge_groups if group.is_active or group.id in context.gge_inputs
    ]
    group_code = {group.id: group.code for group in context.gge_groups}
    rules_by_article: dict[int, list[queries.LimitMappingRef]] = {}
    for rule in context.mappings:
        rules_by_article.setdefault(rule.limit_article_id, []).append(rule)
    contributions = rules.mapped_contributions(context.facts, context.mappings)
    official, preliminary = context.official_periods, context.preliminary_periods

    articles: list[LimitArticleResult] = []
    windows: dict[str, tuple[int, ...]] = {}
    has_mapping: dict[str, bool] = {}
    for article in included:
        row = context.inputs.get(article.id)
        historical = None if row is None else row.historical_actual_rub
        historical_date = None if row is None else row.historical_actual_as_of
        budget = None if row is None else row.budget_rub
        window = rules.fact_window(context.periods, historical_date)
        article_rules = rules_by_article.get(article.id, [])
        mapped = rules.has_mapping_in(article_rules, context.periods)
        months = contributions.get(article.id, {})
        windows[article.code] = window
        has_mapping[article.code] = mapped
        measures = [
            rules.article_measures(
                periods=periods,
                window=window,
                months=months,
                has_input=has_input,
                in_input=row is not None,
                has_mapping=mapped,
                historical_actual=historical,
                budget=budget,
            )
            for periods in (official, preliminary)
        ]
        articles.append(
            LimitArticleResult(
                code=article.code,
                name=article.name,
                section=article.section,
                sort_order=article.sort_order,
                gge_group_code=(
                    None if article.gge_group_id is None else group_code[article.gge_group_id]
                ),
                in_limits_input=row is not None,
                budget=budget,
                historical_actual=historical,
                historical_actual_date=historical_date,
                note=None if row is None else row.note,
                flags=rules.historical_date_flags(historical, historical_date),
                mapping=_mapping_rules(article_rules, context.periods),
                official=measures[0],
                preliminary=measures[1],
            )
        )

    by_code = {result.code: result for result in articles}
    members: dict[str, tuple[str, ...]] = {}
    gge_results: list[GgeGroupResult] = []
    for group in groups:
        member_codes = tuple(
            article.code for article in included if article.gge_group_id == group.id
        )
        members[group.code] = member_codes
        limit_row = context.gge_inputs.get(group.id)
        limit = None if limit_row is None else limit_row.limit_rub
        gge_results.append(
            GgeGroupResult(
                code=group.code,
                name=group.name,
                sort_order=group.sort_order,
                members=member_codes,
                limit=limit,
                adjustment=None if limit_row is None else limit_row.adjustment_rub,
                adjustment_note=None if limit_row is None else limit_row.adjustment_note,
                official=rules.gge_measures(
                    has_input=has_input,
                    limit=limit,
                    members=[(code, by_code[code].official) for code in member_codes],
                ),
                preliminary=rules.gge_measures(
                    has_input=has_input,
                    limit=limit,
                    members=[(code, by_code[code].preliminary) for code in member_codes],
                ),
            )
        )
    return _Calculation(
        meta=_metadata(context),
        articles=tuple(articles),
        gge_groups=tuple(gge_results),
        members=members,
        contributions=contributions,
        windows=windows,
        has_mapping=has_mapping,
    )


def limits_report_from_context(context: LimitsContext) -> LimitsReport:
    """Сводка года: все статьи и группы ГГЭ; итога по всем статьям нет (D121)."""
    calculation = _calculate(context)
    return LimitsReport(
        meta=calculation.meta, articles=calculation.articles, gge_groups=calculation.gge_groups
    )


def article_detail_from_context(context: LimitsContext, code: str) -> LimitArticleDetail:
    """Статья с маппингом и помесячной разбивкой факта по категориям.

    Raises:
        LimitArticleNotFoundError: статьи с таким кодом нет среди статей расчёта.
    """
    calculation = _calculate(context)
    article = next((item for item in calculation.articles if item.code == code), None)
    if article is None:
        raise LimitArticleNotFoundError(code)
    article_id = next(ref.id for ref in context.articles if ref.code == code)
    months_of = calculation.contributions.get(article_id, {})
    rule_of = {rule.category_id: rule for rule in context.mappings}
    window = set(calculation.windows[code])
    official, preliminary = set(context.official_periods), set(context.preliminary_periods)
    months: list[LimitMonth] = []
    for period in context.periods:
        # Факт месяца есть у OPEN и CLOSED; NO_DATA — «данных нет», а не ноль.
        has_fact = period in preliminary and calculation.has_mapping[code]
        categories = months_of.get(period, {}) if has_fact else {}
        ordered = sorted(
            categories.items(), key=lambda item: (rule_of[item[0]].category_sort_order, item[0])
        )
        months.append(
            LimitMonth(
                period_id=period,
                status=context.statuses[period],
                in_window=period in window,
                in_official=period in official and period in window,
                in_preliminary=period in preliminary and period in window,
                current_actual=(
                    rules.money(sum(categories.values(), rules.ZERO)) if has_fact else None
                ),
                categories=tuple(
                    CategoryContribution(
                        category_code=rule_of[category_id].category_code,
                        category_name=rule_of[category_id].category_name,
                        amount=rules.money(amount),
                    )
                    for category_id, amount in ordered
                ),
            )
        )
    return LimitArticleDetail(meta=calculation.meta, article=article, months=tuple(months))


def gge_group_detail_from_context(context: LimitsContext, code: str) -> GgeGroupDetail:
    """Группа ГГЭ со строками статей-членов: их показатели — их вклад в группу.

    Raises:
        GgeGroupNotFoundError: группы с таким кодом нет среди групп расчёта.
    """
    calculation = _calculate(context)
    group = next((item for item in calculation.gge_groups if item.code == code), None)
    if group is None:
        raise GgeGroupNotFoundError(code)
    member_codes = set(calculation.members[code])
    return GgeGroupDetail(
        meta=calculation.meta,
        group=group,
        members=tuple(item for item in calculation.articles if item.code in member_codes),
    )


def calculate_limits_report(connection: Connection, *, year: int) -> LimitsReport:
    """Сводка лимитов года на переданном подключении (для CLI и тестов)."""
    return limits_report_from_context(build_limits_context(connection, year=year))
