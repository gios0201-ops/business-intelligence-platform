"""Read-only слой запросов: снимок активных версий, справочники и агрегаты.

Агрегаты получают **снимок** активных версий — пары «батч, период» — и не соединяются с
живой таблицей `dataset_version_active`. Снимок читается один раз на запрос контекстом
расчёта (`context.py`), поэтому один результат Dashboard не смешивает версии данных, даже
если между отдельными расчётами активная версия переключилась (D47).

Снимка достаточно для согласованности строк: факты неизменяемы в пределах батча. Импорт
вставляет их в той же транзакции, что и указатель активности, а откат переключает указатели
и ничего не удаляет. Зафиксированный набор батчей однозначно задаёт данные, поэтому чтению
не нужны блокировки; опережающие чтения контекста объединяет короткая транзакция
`REPEATABLE READ READ ONLY` (`context.snapshot_connection`).

Запись на стороне импорта по-прежнему берёт `SELECT … FOR UPDATE`
(`imports.application.versioning`): она переключает указатели, чтение — нет.

Слой ничего не пишет и не интерпретирует знаки сумм.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import Connection, text

from app.services.calculations.dto import LimitsAvailability
from app.services.imports.application.periods import NO_DATA

DATASET_FIN_FACT: Final = "FIN_FACT"
DATASET_FIN_PLAN: Final = "FIN_PLAN"
DATASET_HEADCOUNT_PLAN: Final = "HEADCOUNT_PLAN"
DATASET_HEADCOUNT_FACT: Final = "HEADCOUNT_FACT"
DATASET_OPENING_BALANCE: Final = "OPENING_BALANCE"
DATASET_LIMITS_INPUT: Final = "LIMITS_INPUT"
LIMIT_DATASETS: Final = (DATASET_LIMITS_INPUT, "LIMITS_ACTUAL_SNAPSHOT")

GROUP_KIND_INCOME: Final = "income"
GROUP_KIND_EXPENSE: Final = "expense"

MEASURE_PLAN: Final = "PLAN"
MEASURE_FACT: Final = "FACT"

# Лимиты года недоступны: нет применённой загрузки входных значений `LIMITS_INPUT` (D118).
LIMITS_NO_INPUT_REASON: Final = "NO_LIMITS_INPUT"

# Пара активной версии: (batch_id, period_id).
ActivePair = tuple[int, int]

# Единственное определение «активной строки»: её батч и период входят в снимок.
_SNAPSHOT_JOIN: Final = (
    "JOIN unnest(CAST(:batch_ids AS bigint[]), CAST(:period_ids AS integer[])) "
    "AS a(batch_id, period_id) "
    "ON a.batch_id = {alias}.import_batch_id AND a.period_id = {alias}.period_id"
)


def _snapshot_params(active: Sequence[ActivePair]) -> dict[str, list[int]]:
    return {
        "batch_ids": [batch_id for batch_id, _ in active],
        "period_ids": [period_id for _, period_id in active],
    }


@dataclass(frozen=True, slots=True)
class GroupRef:
    """Группа статей справочника."""

    id: int
    code: str
    name: str
    kind: str
    sort_order: int

    @property
    def is_expense(self) -> bool:
        return self.kind == GROUP_KIND_EXPENSE


@dataclass(frozen=True, slots=True)
class CategoryRef:
    """Категория справочника с принадлежностью к группе."""

    id: int
    code: str
    name: str
    group_id: int
    sort_order: int
    is_active: bool


@dataclass(frozen=True, slots=True)
class PersonnelGroupRef:
    """Группа персонала; иерархия задаётся `parent_id`."""

    id: int
    code: str
    name: str
    parent_id: int | None
    sort_order: int


@dataclass(frozen=True, slots=True)
class PlanVersionRef:
    """Активная версия плана года."""

    id: int
    code: str
    name: str


@dataclass(frozen=True, slots=True)
class OpeningBalance:
    """Остаток на начало года из активной версии набора."""

    amount: Decimal | None
    is_confirmed: bool | None
    source_ref: str | None


@dataclass(frozen=True, slots=True)
class ActiveVersion:
    """Активный батч набора данных в периоде на момент чтения снимка.

    Поля `batch_*` — свойства самого батча: по ним контекст проверяет, что указатель не
    противоречит инвариантам импорта.
    """

    dataset_type: str
    plan_version_id: int | None
    period_id: int
    batch_id: int
    batch_plan_version_id: int | None
    batch_status: str
    batch_period_from: int
    batch_period_to: int
    batch_applied_at: datetime | None = None
    batch_version_no: int | None = None


@dataclass(frozen=True, slots=True)
class YearCalendar:
    """Настроенные месяцы года, статусы периодов наборов факта и даты актуализации месяцев."""

    periods: tuple[int, ...]
    statuses: dict[str, dict[int, str]]
    #: Дата, на которую актуальны данные месяца; нет записи — месяц не актуализировали (D155).
    actualization: dict[int, date | None]


# --- справочники ----------------------------------------------------------------


def load_groups(connection: Connection) -> tuple[GroupRef, ...]:
    rows = connection.execute(
        text(
            "SELECT group_id, code, name, kind, sort_order FROM dim_group "
            "ORDER BY sort_order, group_id"
        )
    ).all()
    return tuple(
        GroupRef(row.group_id, row.code, row.name, row.kind, row.sort_order) for row in rows
    )


def load_categories(connection: Connection) -> tuple[CategoryRef, ...]:
    rows = connection.execute(
        text(
            "SELECT category_id, code, name, group_id, sort_order, is_active "
            "FROM dim_category ORDER BY group_id, sort_order, category_id"
        )
    ).all()
    return tuple(
        CategoryRef(
            row.category_id, row.code, row.name, row.group_id, row.sort_order, row.is_active
        )
        for row in rows
    )


def load_personnel_groups(connection: Connection) -> tuple[PersonnelGroupRef, ...]:
    rows = connection.execute(
        text(
            "SELECT personnel_group_id, code, name, parent_id, sort_order "
            "FROM dim_personnel_group ORDER BY sort_order, personnel_group_id"
        )
    ).all()
    return tuple(
        PersonnelGroupRef(row.personnel_group_id, row.code, row.name, row.parent_id, row.sort_order)
        for row in rows
    )


def active_plan_version(connection: Connection, year: int) -> PlanVersionRef | None:
    """Активная версия плана года; их не может быть больше одной (частичный индекс)."""
    row = connection.execute(
        text(
            "SELECT plan_version_id, code, name FROM plan_version "
            "WHERE year = :year AND status = 'ACTIVE'"
        ),
        {"year": year},
    ).one_or_none()
    return None if row is None else PlanVersionRef(row.plan_version_id, row.code, row.name)


# --- статусы и снимок версий -----------------------------------------------------


def load_period_statuses(
    connection: Connection, periods: Sequence[int], dataset_types: Sequence[str]
) -> dict[str, dict[int, str]]:
    """Статусы периодов нескольких наборов одним запросом; нет записи — `NO_DATA`."""
    statuses = {dataset_type: dict.fromkeys(periods, NO_DATA) for dataset_type in dataset_types}
    rows = connection.execute(
        text(
            "SELECT dataset_type, period_id, status FROM period_data_status "
            "WHERE dataset_type = ANY(:dataset_types) AND period_id = ANY(:periods)"
        ),
        {"dataset_types": list(dataset_types), "periods": list(periods)},
    ).all()
    for row in rows:
        statuses[row.dataset_type][row.period_id] = row.status
    return statuses


def load_year_calendar(
    connection: Connection, year: int, dataset_types: Sequence[str]
) -> YearCalendar:
    """Месяцы года из `dim_period`, статусы наборов и даты актуализации одним запросом.

    Нет записи статуса — `NO_DATA`; нет записи актуализации — месяц не актуализировали (D155).
    Дата принадлежит месяцу, а не набору: она одна на весь BI за этот месяц.
    """
    rows = connection.execute(
        text(
            "SELECT p.period_id, s.dataset_type, s.status, a.actualization_date "
            "FROM dim_period p "
            "LEFT JOIN period_data_status s ON s.period_id = p.period_id "
            "AND s.dataset_type = ANY(:dataset_types) "
            "LEFT JOIN period_actualization a ON a.period_id = p.period_id "
            "WHERE p.year = :year ORDER BY p.period_id"
        ),
        {"year": year, "dataset_types": list(dataset_types)},
    ).all()
    periods = tuple(sorted({row.period_id for row in rows}))
    statuses = {dataset_type: dict.fromkeys(periods, NO_DATA) for dataset_type in dataset_types}
    actualization: dict[int, date | None] = dict.fromkeys(periods, None)
    for row in rows:
        if row.dataset_type is not None:
            statuses[row.dataset_type][row.period_id] = row.status
        actualization[row.period_id] = row.actualization_date
    return YearCalendar(periods=periods, statuses=statuses, actualization=actualization)


@dataclass(frozen=True, slots=True)
class CatalogRow:
    """Месяц календаря и статус набора; нет записи статуса — `NO_DATA`."""

    period_id: int
    year: int
    month: int
    quarter: int
    status: str


def load_period_catalog(connection: Connection, dataset_type: str) -> tuple[CatalogRow, ...]:
    """Все месяцы `dim_period` со статусом набора одним запросом."""
    rows = connection.execute(
        text(
            "SELECT p.period_id, p.year, p.month, p.quarter, s.status FROM dim_period p "
            "LEFT JOIN period_data_status s ON s.period_id = p.period_id "
            "AND s.dataset_type = :dataset_type "
            "ORDER BY p.period_id"
        ),
        {"dataset_type": dataset_type},
    ).all()
    return tuple(
        CatalogRow(
            period_id=row.period_id,
            year=row.year,
            month=row.month,
            quarter=row.quarter,
            status=row.status or NO_DATA,
        )
        for row in rows
    )


def load_active_versions(
    connection: Connection,
    periods: Sequence[int],
    *,
    any_period_datasets: Sequence[str] = LIMIT_DATASETS,
) -> tuple[ActiveVersion, ...]:
    """Снимок активных версий: все наборы за периоды года и лимиты за любой период.

    Готовность лимитов определяется наличием активной версии в любом периоде (D34), поэтому
    их указатели попадают в тот же снимок, а не читаются отдельным запросом.
    """
    rows = connection.execute(
        text(
            "SELECT a.dataset_type, a.plan_version_id, a.period_id, a.batch_id, "
            "       b.plan_version_id AS batch_plan_version_id, b.status AS batch_status, "
            "       b.period_from AS batch_period_from, b.period_to AS batch_period_to, "
            "       b.applied_at AS batch_applied_at, b.version_no AS batch_version_no "
            "FROM dataset_version_active a JOIN import_batch b ON b.batch_id = a.batch_id "
            "WHERE a.period_id = ANY(:periods) OR a.dataset_type = ANY(:any_period_datasets) "
            "ORDER BY a.dataset_type, a.plan_version_id, a.period_id"
        ),
        {"periods": list(periods), "any_period_datasets": list(any_period_datasets)},
    ).all()
    return tuple(
        ActiveVersion(
            dataset_type=row.dataset_type,
            plan_version_id=row.plan_version_id,
            period_id=row.period_id,
            batch_id=row.batch_id,
            batch_plan_version_id=row.batch_plan_version_id,
            batch_status=row.batch_status,
            batch_period_from=row.batch_period_from,
            batch_period_to=row.batch_period_to,
            batch_applied_at=row.batch_applied_at,
            batch_version_no=row.batch_version_no,
        )
        for row in rows
    )


# --- факт -----------------------------------------------------------------------


def fact_by_category(
    connection: Connection, active: Sequence[ActivePair]
) -> dict[tuple[int, int], Decimal]:
    """Факт по (период, категория) из батчей снимка `FIN_FACT`."""
    if not active:
        return {}
    rows = connection.execute(
        text(
            "SELECT f.period_id, f.category_id, sum(f.amount_rub) AS total "
            "FROM fact_finance f "
            + _SNAPSHOT_JOIN.format(alias="f")
            + " GROUP BY f.period_id, f.category_id"
        ),
        _snapshot_params(active),
    ).all()
    return {(row.period_id, row.category_id): row.total for row in rows}


# --- план -----------------------------------------------------------------------


def plan_group_level(
    connection: Connection, plan_version_id: int, active: Sequence[ActivePair]
) -> dict[tuple[int, int], Decimal]:
    """План уровня группы (категория не указана, D9) из батчей снимка `FIN_PLAN`."""
    if not active:
        return {}
    rows = connection.execute(
        text(
            "SELECT p.period_id, p.group_id, sum(p.amount_rub) AS total "
            "FROM fact_plan_finance p "
            + _SNAPSHOT_JOIN.format(alias="p")
            + " WHERE p.plan_version_id = :plan_version_id AND p.category_id IS NULL "
            "GROUP BY p.period_id, p.group_id"
        ),
        {**_snapshot_params(active), "plan_version_id": plan_version_id},
    ).all()
    return {(row.period_id, row.group_id): row.total for row in rows}


def plan_category_level(
    connection: Connection, plan_version_id: int, active: Sequence[ActivePair]
) -> dict[tuple[int, int], Decimal]:
    """План уровня категории из батчей снимка `FIN_PLAN`."""
    if not active:
        return {}
    rows = connection.execute(
        text(
            "SELECT p.period_id, p.category_id, sum(p.amount_rub) AS total "
            "FROM fact_plan_finance p "
            + _SNAPSHOT_JOIN.format(alias="p")
            + " WHERE p.plan_version_id = :plan_version_id AND p.category_id IS NOT NULL "
            "GROUP BY p.period_id, p.category_id"
        ),
        {**_snapshot_params(active), "plan_version_id": plan_version_id},
    ).all()
    return {(row.period_id, row.category_id): row.total for row in rows}


# --- остаток и численность -------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FactRow:
    """Строка факта для детализации: то, что реально есть в `fact_finance`."""

    fact_id: int
    period_id: int
    operation_date: date
    group_code: str
    group_name: str
    category_code: str
    category_name: str
    site_code: str | None
    site_name: str | None
    amount_rub: Decimal
    source_ref: str | None
    description: str | None


_FACT_ROWS_FROM: Final = (
    "FROM fact_finance f "
    + _SNAPSHOT_JOIN.format(alias="f")
    + " JOIN dim_category c ON c.category_id = f.category_id "
    "JOIN dim_group g ON g.group_id = c.group_id "
    "LEFT JOIN dim_site s ON s.site_id = f.site_id "
    "WHERE f.period_id = ANY(:periods)"
)


def count_fact_rows(
    connection: Connection,
    active: Sequence[ActivePair],
    *,
    periods: Sequence[int],
    category_ids: Sequence[int] | None = None,
) -> int:
    """Сколько строк факта попадает в детализацию при текущем фильтре."""
    if not active or not periods:
        return 0
    condition = "" if category_ids is None else " AND f.category_id = ANY(:category_ids)"
    params: dict[str, object] = {
        **_snapshot_params(active),
        "periods": list(periods),
    }
    if category_ids is not None:
        params["category_ids"] = list(category_ids)
    return int(
        connection.execute(text("SELECT count(*) " + _FACT_ROWS_FROM + condition), params).scalar()
        or 0
    )


def fact_rows(
    connection: Connection,
    active: Sequence[ActivePair],
    *,
    periods: Sequence[int],
    category_ids: Sequence[int] | None = None,
    limit: int,
    offset: int = 0,
) -> tuple[FactRow, ...]:
    """Страница строк факта снимка в стабильном порядке.

    Порядок — период, группа, категория, дата, идентификатор: одинаковый запрос всегда
    возвращает одинаковую страницу, иначе постраничная выдача теряет и дублирует строки.
    """
    if not active or not periods or limit <= 0:
        return ()
    condition = "" if category_ids is None else " AND f.category_id = ANY(:category_ids)"
    params: dict[str, object] = {
        **_snapshot_params(active),
        "periods": list(periods),
        "limit": limit,
        "offset": offset,
    }
    if category_ids is not None:
        params["category_ids"] = list(category_ids)
    rows = connection.execute(
        text(
            "SELECT f.fact_id, f.period_id, f.operation_date, "
            "       g.code AS group_code, g.name AS group_name, "
            "       c.code AS category_code, c.name AS category_name, "
            "       s.code AS site_code, s.name AS site_name, "
            "       f.amount_rub, f.source_ref, f.description "
            + _FACT_ROWS_FROM
            + condition
            + " ORDER BY f.period_id, g.sort_order, c.sort_order, f.operation_date, f.fact_id "
            "LIMIT :limit OFFSET :offset"
        ),
        params,
    ).all()
    return tuple(
        FactRow(
            fact_id=row.fact_id,
            period_id=row.period_id,
            operation_date=row.operation_date,
            group_code=row.group_code,
            group_name=row.group_name,
            category_code=row.category_code,
            category_name=row.category_name,
            site_code=row.site_code,
            site_name=row.site_name,
            amount_rub=row.amount_rub,
            source_ref=row.source_ref,
            description=row.description,
        )
        for row in rows
    )


def opening_balance(connection: Connection, year: int, batch_ids: Sequence[int]) -> OpeningBalance:
    """Начальный остаток года из батчей снимка `OPENING_BALANCE`."""
    if not batch_ids:
        return OpeningBalance(None, None, None)
    row = connection.execute(
        text(
            "SELECT sum(o.amount_rub) AS total, bool_and(o.is_confirmed) AS confirmed, "
            "       min(o.source_ref) AS source_ref "
            "FROM fact_opening_balance o "
            "WHERE o.year = :year AND o.import_batch_id = ANY(:batch_ids)"
        ),
        {"year": year, "batch_ids": list(batch_ids)},
    ).one()
    return OpeningBalance(row.total, row.confirmed, row.source_ref)


def headcount_values(
    connection: Connection, *, measure: str, active: Sequence[ActivePair]
) -> dict[tuple[int, int], Decimal | None]:
    """Численность по (период, группа персонала) из батчей снимка.

    Значение `None` сохраняется: «данных нет» и ноль — разные состояния.
    """
    if not active:
        return {}
    rows = connection.execute(
        text(
            "SELECT h.period_id, h.personnel_group_id, h.value "
            "FROM fact_headcount h "
            + _SNAPSHOT_JOIN.format(alias="h")
            + " WHERE h.measure = :measure"
        ),
        {**_snapshot_params(active), "measure": measure},
    ).all()
    return {(row.period_id, row.personnel_group_id): row.value for row in rows}


# --- лимиты ----------------------------------------------------------------------


def limits_input_period(year: int) -> int:
    """Период указателя активной версии `LIMITS_INPUT` года: январь года даты актуальности."""
    return year * 100 + 1


def limits_availability(connection: Connection, *, year: int) -> LimitsAvailability:
    """Есть ли активная загрузка `LIMITS_INPUT` года — отдельным запросом, без контекста."""
    active = connection.execute(
        text(
            "SELECT count(*) FROM dataset_version_active "
            "WHERE dataset_type = :dataset_type AND period_id = :period_id"
        ),
        {"dataset_type": DATASET_LIMITS_INPUT, "period_id": limits_input_period(year)},
    ).scalar_one()
    return limits_status(active=bool(active))


def limits_status(*, active: bool) -> LimitsAvailability:
    """Доступность лимитов года по наличию активной версии `LIMITS_INPUT` этого года (D118).

    Снимок факта `LIMITS_ACTUAL_SNAPSHOT` на доступность не влияет (D114), указатель другого
    года — тоже. Проверяется активность версии, а не наличие строк.
    """
    if active:
        return LimitsAvailability(available=True)
    return LimitsAvailability(
        available=False,
        reason=LIMITS_NO_INPUT_REASON,
        details=(
            "Для года нет применённой загрузки входных значений лимитов (LIMITS_INPUT): "
            "бюджеты, исторический факт и лимиты ГГЭ не заданы."
        ),
    )


@dataclass(frozen=True, slots=True)
class LimitArticleRef:
    """Статья лимита справочника (`dim_limit_article`)."""

    id: int
    code: str
    name: str
    section: str
    sort_order: int
    is_active: bool
    gge_group_id: int | None


@dataclass(frozen=True, slots=True)
class GgeGroupRef:
    """Группа лимита ГГЭ справочника (`dim_gge_group`)."""

    id: int
    code: str
    name: str
    sort_order: int
    is_active: bool


@dataclass(frozen=True, slots=True)
class LimitMappingRef:
    """Подтверждённое правило «статья лимита → категория» (`map_limit_article_category`)."""

    limit_article_id: int
    category_id: int
    category_code: str
    category_name: str
    category_sort_order: int
    site_id: int | None
    site_code: str | None
    share: Decimal
    valid_from: date
    valid_to: date | None


@dataclass(frozen=True, slots=True)
class LimitInputRow:
    """Входные значения статьи в загрузке `LIMITS_INPUT` (`fact_limit_input`).

    `as_of_date` — «Дата актуальности» файла прежней версии; у шаблона v3 её нет (`None`),
    и актуальность в BI задаётся отдельным параметром представления (D145, D147).
    """

    as_of_date: date | None
    budget_rub: Decimal | None
    historical_actual_rub: Decimal | None
    historical_actual_as_of: date | None
    note: str | None


@dataclass(frozen=True, slots=True)
class GgeLimitInputRow:
    """Лимит ГГЭ группы в загрузке `LIMITS_INPUT` (`fact_gge_limit_input`)."""

    limit_rub: Decimal
    adjustment_rub: Decimal | None
    adjustment_note: str | None


def load_limit_articles(connection: Connection) -> tuple[LimitArticleRef, ...]:
    rows = connection.execute(
        text(
            "SELECT limit_article_id, code, name, section, sort_order, is_active, gge_group_id "
            "FROM dim_limit_article ORDER BY sort_order, limit_article_id"
        )
    ).all()
    return tuple(
        LimitArticleRef(
            row.limit_article_id,
            row.code,
            row.name,
            row.section,
            row.sort_order,
            row.is_active,
            row.gge_group_id,
        )
        for row in rows
    )


def load_gge_groups(connection: Connection) -> tuple[GgeGroupRef, ...]:
    rows = connection.execute(
        text(
            "SELECT gge_group_id, code, name, sort_order, is_active FROM dim_gge_group "
            "ORDER BY sort_order, gge_group_id"
        )
    ).all()
    return tuple(
        GgeGroupRef(row.gge_group_id, row.code, row.name, row.sort_order, row.is_active)
        for row in rows
    )


def load_limit_mappings(connection: Connection) -> tuple[LimitMappingRef, ...]:
    """Только подтверждённые правила маппинга (D114): неподтверждённое правило не используется."""
    rows = connection.execute(
        text(
            "SELECT m.limit_article_id, m.category_id, c.code AS category_code, "
            "       c.name AS category_name, c.sort_order AS category_sort_order, "
            "       m.site_id, s.code AS site_code, m.share, m.valid_from, m.valid_to "
            "FROM map_limit_article_category m "
            "JOIN dim_category c ON c.category_id = m.category_id "
            "LEFT JOIN dim_site s ON s.site_id = m.site_id "
            "WHERE m.is_confirmed "
            "ORDER BY m.limit_article_id, c.sort_order, m.valid_from, m.id"
        )
    ).all()
    return tuple(
        LimitMappingRef(
            limit_article_id=row.limit_article_id,
            category_id=row.category_id,
            category_code=row.category_code,
            category_name=row.category_name,
            category_sort_order=row.category_sort_order,
            site_id=row.site_id,
            site_code=row.site_code,
            share=row.share,
            valid_from=row.valid_from,
            valid_to=row.valid_to,
        )
        for row in rows
    )


def limit_input_rows(connection: Connection, batch_id: int) -> dict[int, LimitInputRow]:
    """Входные значения статей активной загрузки `LIMITS_INPUT`: статья → строка."""
    rows = connection.execute(
        text(
            "SELECT limit_article_id, as_of_date, budget_rub, historical_actual_rub, "
            "       historical_actual_as_of, note "
            "FROM fact_limit_input WHERE import_batch_id = :batch_id"
        ),
        {"batch_id": batch_id},
    ).all()
    return {
        row.limit_article_id: LimitInputRow(
            as_of_date=row.as_of_date,
            budget_rub=row.budget_rub,
            historical_actual_rub=row.historical_actual_rub,
            historical_actual_as_of=row.historical_actual_as_of,
            note=row.note,
        )
        for row in rows
    }


def gge_limit_input_rows(connection: Connection, batch_id: int) -> dict[int, GgeLimitInputRow]:
    """Лимиты ГГЭ групп активной загрузки `LIMITS_INPUT`: группа → строка."""
    rows = connection.execute(
        text(
            "SELECT gge_group_id, gge_current_limit_rub, adjustment_rub, adjustment_note "
            "FROM fact_gge_limit_input WHERE import_batch_id = :batch_id"
        ),
        {"batch_id": batch_id},
    ).all()
    return {
        row.gge_group_id: GgeLimitInputRow(
            limit_rub=row.gge_current_limit_rub,
            adjustment_rub=row.adjustment_rub,
            adjustment_note=row.adjustment_note,
        )
        for row in rows
    }


def fact_by_category_site(
    connection: Connection, active: Sequence[ActivePair]
) -> dict[tuple[int, int, int | None], Decimal]:
    """Факт по (период, категория, площадка) из батчей снимка `FIN_FACT`.

    Площадка нужна правилам маппинга, ограниченным площадкой (`site_id`), — для лимитов.
    """
    if not active:
        return {}
    rows = connection.execute(
        text(
            "SELECT f.period_id, f.category_id, f.site_id, sum(f.amount_rub) AS total "
            "FROM fact_finance f "
            + _SNAPSHOT_JOIN.format(alias="f")
            + " GROUP BY f.period_id, f.category_id, f.site_id"
        ),
        _snapshot_params(active),
    ).all()
    return {(row.period_id, row.category_id, row.site_id): row.total for row in rows}
