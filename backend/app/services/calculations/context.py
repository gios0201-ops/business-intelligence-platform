"""Контекст расчётов одного запроса Dashboard (D47).

Контекст живёт ровно один use-case — будущий HTTP-запрос или запуск CLI. Это не кеш между
запросами, не singleton и не Redis: экземпляр создаётся, используется и выбрасывается вместе
с подключением к БД, через которое построен.

При создании контекст один раз читает и фиксирует:

* статусы периодов года для `FIN_FACT` и `HEADCOUNT_FACT` (одним запросом);
* снимок активных версий всех наборов за периоды года;
* активную версию плана года;
* справочники групп и категорий;
* начальный остаток по снимку и готовность лимитов.

То, что нужно не каждому расчёту, загружается лениво и тоже один раз: группы персонала,
агрегаты факта и плана, численность. Агрегаты фильтруются по зафиксированному снимку пар
«батч, период», а не по живому указателю активности, поэтому все расчёты одного контекста
видят одни и те же версии данных, даже если между ними активная версия переключилась.

Опережающие чтения (статусы, указатели, версия плана, справочники) — отдельные запросы.
Чтобы и они видели один момент БД, запрос выполняется в `snapshot_connection`: короткой
транзакции `REPEATABLE READ READ ONLY`. В PostgreSQL она не берёт блокировок и не мешает
импорту — читатели и писатели в MVCC друг друга не ждут.
"""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from functools import cached_property

from sqlalchemy import Connection, Engine

from app.services.calculations import queries
from app.services.calculations.dto import (
    ActualizationState,
    CalculationMetadata,
    LimitsAvailability,
    PeriodRef,
)
from app.services.calculations.errors import DataStateInconsistentError, YearNotAvailableError
from app.services.calculations.period_context import (
    DATASET_FIN_FACT,
    DATASET_HEADCOUNT_FACT,
    PeriodContext,
    period_context_from_statuses,
    year_periods,
)
from app.services.imports.application.lifecycle import APPLIED
from app.services.imports.application.periods import NO_DATA

STATUS_DATASETS = (DATASET_FIN_FACT, DATASET_HEADCOUNT_FACT)


@contextmanager
def snapshot_connection(engine: Engine) -> Iterator[Connection]:
    """Подключение одного запроса Dashboard: короткая read-only транзакция без блокировок."""
    with engine.connect() as connection:
        connection.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)
        with connection.begin():
            yield connection


def actualization_of(
    periods_with_data: Sequence[int], dates: Mapping[int, date | None]
) -> ActualizationState:
    """Состояние актуализации набора месяцев по их датам (D155).

    Дата принадлежит месяцу, а не набору данных: пользователь спрашивает, на какую дату
    актуален февраль, а не февраль по деньгам и февраль по численности по отдельности.

    Период целиком актуален только до самой старой из дат своих месяцев, поэтому
    `effective_date` — минимум. Если хотя бы у одного месяца с данными даты нет, общей даты
    не существует: состояние `INCOMPLETE` и перечень таких месяцев. Если дат нет нигде —
    `NONE`: система ничего не утверждает, а не утверждает ложное.

    Функция общая для всех экранов, где показывают данные периода: Dashboard, «Справка» и
    лимиты обязаны отвечать на вопрос «на какую дату» одинаково.
    """
    known_by_period = {period_id: dates.get(period_id) for period_id in periods_with_data}
    known = [value for value in known_by_period.values() if value is not None]
    if not known:
        return ActualizationState(status="NONE", effective_date=None, missing_periods=())
    missing = tuple(sorted(period for period, value in known_by_period.items() if value is None))
    if missing:
        return ActualizationState(status="INCOMPLETE", effective_date=None, missing_periods=missing)
    return ActualizationState(status="COMPLETE", effective_date=min(known), missing_periods=())


class CalculationContext:
    """Согласованный read-side снимок данных одного года для набора расчётов."""

    def __init__(
        self,
        connection: Connection,
        *,
        year: int,
        statuses: Mapping[str, Mapping[int, str]],
        actualization: Mapping[int, date | None],
        active_versions: tuple[queries.ActiveVersion, ...],
        plan_version: queries.PlanVersionRef | None,
        groups: tuple[queries.GroupRef, ...],
        categories: tuple[queries.CategoryRef, ...],
        opening_balance: queries.OpeningBalance,
        limits: LimitsAvailability,
    ) -> None:
        self._connection = connection
        self.year = year
        self.periods = year_periods(year)
        self._statuses = statuses
        self._actualization = actualization
        self.active_versions = active_versions
        self.plan_version = plan_version
        self.groups = groups
        self.categories = categories
        self.opening_balance = opening_balance
        self.limits = limits

    # --- справочники и периоды ---------------------------------------------------

    @property
    def connection(self) -> Connection:
        """Подключение снимка: дочитывать данные можно только через него.

        Детализация читает строки факта в той же транзакции `REPEATABLE READ`, что и
        агрегаты, — иначе страница строк могла бы относиться к другой версии данных.
        """
        return self._connection

    @property
    def income_groups(self) -> tuple[queries.GroupRef, ...]:
        return tuple(group for group in self.groups if not group.is_expense)

    @property
    def expense_groups(self) -> tuple[queries.GroupRef, ...]:
        return tuple(group for group in self.groups if group.is_expense)

    def statuses_for(self, dataset_type: str) -> Mapping[int, str]:
        return self._statuses[dataset_type]

    def period_context(
        self,
        month: int | None = None,
        *,
        quarter: int | None = None,
        period_range: tuple[int, int] | None = None,
        dataset_type: str = DATASET_FIN_FACT,
    ) -> PeriodContext:
        """Контекст периода из зафиксированных статусов — без запроса к БД."""
        return period_context_from_statuses(
            year=self.year,
            statuses=self.statuses_for(dataset_type),
            month=month,
            quarter=quarter,
            period_range=period_range,
            dataset_type=dataset_type,
        )

    def actualization_state(self, periods: Sequence[int]) -> ActualizationState:
        """Дата актуализации выбранного периода (D155).

        В расчёт идут месяцы с данными факта: месяц, в котором данных нет, актуализировать
        нечем, и требовать для него дату — значит выдумывать неполноту.
        """
        with_data = [
            period_id
            for period_id in periods
            if any(
                self._statuses.get(dataset, {}).get(period_id, NO_DATA) != NO_DATA
                for dataset in STATUS_DATASETS
            )
        ]
        return actualization_of(with_data, self._actualization)

    def active_pairs(
        self, dataset_type: str, *, plan_version_id: int | None = None
    ) -> tuple[queries.ActivePair, ...]:
        """Пары «батч, период» снимка для набора (и версии плана)."""
        return tuple(
            (version.batch_id, version.period_id)
            for version in self.active_versions
            if version.dataset_type == dataset_type and version.plan_version_id == plan_version_id
        )

    # --- ленивые данные -----------------------------------------------------------

    @cached_property
    def personnel_groups(self) -> tuple[queries.PersonnelGroupRef, ...]:
        return queries.load_personnel_groups(self._connection)

    @cached_property
    def fact_by_category(self) -> dict[tuple[int, int], Decimal]:
        return queries.fact_by_category(self._connection, self.active_pairs(DATASET_FIN_FACT))

    @cached_property
    def fact_by_group(self) -> dict[tuple[int, int], Decimal]:
        """Факт групп — сумма уже прочитанного факта категорий, без повторного чтения строк."""
        group_of = {category.id: category.group_id for category in self.categories}
        totals: dict[tuple[int, int], Decimal] = {}
        for (period, category_id), amount in self.fact_by_category.items():
            key = (period, group_of[category_id])
            totals[key] = totals.get(key, Decimal(0)) + amount
        return totals

    @cached_property
    def plan_group_rows(self) -> dict[tuple[int, int], Decimal]:
        if self.plan_version is None:
            return {}
        return queries.plan_group_level(self._connection, self.plan_version.id, self._plan_pairs())

    @cached_property
    def plan_category_rows(self) -> dict[tuple[int, int], Decimal]:
        if self.plan_version is None:
            return {}
        return queries.plan_category_level(
            self._connection, self.plan_version.id, self._plan_pairs()
        )

    @cached_property
    def headcount_plan(self) -> dict[tuple[int, int], Decimal | None]:
        return queries.headcount_values(
            self._connection,
            measure=queries.MEASURE_PLAN,
            active=self.active_pairs(queries.DATASET_HEADCOUNT_PLAN),
        )

    @cached_property
    def headcount_fact(self) -> dict[tuple[int, int], Decimal | None]:
        return queries.headcount_values(
            self._connection,
            measure=queries.MEASURE_FACT,
            active=self.active_pairs(queries.DATASET_HEADCOUNT_FACT),
        )

    def _plan_pairs(self) -> tuple[queries.ActivePair, ...]:
        assert self.plan_version is not None
        return self.active_pairs(queries.DATASET_FIN_PLAN, plan_version_id=self.plan_version.id)

    # --- метаданные ---------------------------------------------------------------

    def metadata(self, period: PeriodContext) -> CalculationMetadata:
        """Состояние данных для результата: одинаковое во всех расчётах контекста."""
        return CalculationMetadata(
            year=self.year,
            period_id=period.requested_period_id,
            period_status=period.requested_period_status,
            preliminary=period.is_preliminary,
            last_closed_period=period.last_closed_period,
            fact_through_period=period.fact_through_period,
            opening_balance_confirmed=self.opening_balance.is_confirmed,
            limits_available=self.limits.available,
            limits_reason=self.limits.reason,
            plan_version_code=None if self.plan_version is None else self.plan_version.code,
            mode=period.mode,
            quarter=period.requested_quarter,
            periods=period.requested_periods,
            period_statuses=tuple(
                (item, period.status_of(item)) for item in period.requested_periods
            ),
            actualization=self.actualization_state(period.actualization_periods),
        )

    def period_ref(self, period: PeriodContext) -> PeriodRef:
        """Описание периода расчёта для блоков сравнения и статуса данных."""
        return PeriodRef(
            mode=period.mode,
            periods=period.requested_periods,
            period_id=period.requested_period_id,
            quarter=period.requested_quarter,
            status=period.requested_period_status,
            preliminary=period.is_preliminary,
            has_fact=period.has_fact,
        )


def verify_calendar(calendar: queries.YearCalendar, *, year: int) -> None:
    """Год должен быть настроен в `dim_period` целиком: 12 месяцев."""
    if not calendar.periods:
        raise YearNotAvailableError(year)
    if calendar.periods != year_periods(year):
        raise DataStateInconsistentError(
            f"календарь года {year} неполный: в dim_period {len(calendar.periods)} мес."
        )


def verify_active_versions(active_versions: tuple[queries.ActiveVersion, ...]) -> None:
    """Указатель активности не должен противоречить инвариантам импорта.

    Активен только применённый батч (`APPLIED` — активен хотя бы в одном периоде) той же
    версии плана и только в периоде своего scope. Иное состояние нельзя показать как `NULL`:
    данные неизвестного происхождения попали бы в Dashboard.

    Совпадение набора данных здесь не проверяется: его гарантирует составной внешний ключ
    `fk_dataset_version_active_batch` (`batch_id`, `dataset_type`).
    """
    for version in active_versions:
        problems: list[str] = []
        if version.batch_plan_version_id != version.plan_version_id:
            problems.append(f"версия плана батча {version.batch_plan_version_id}")
        if version.batch_status != APPLIED:
            problems.append(f"статус батча {version.batch_status}")
        if not version.batch_period_from <= version.period_id <= version.batch_period_to:
            problems.append(
                f"период вне scope {version.batch_period_from}…{version.batch_period_to}"
            )
        if problems:
            raise DataStateInconsistentError(
                f"указатель {version.dataset_type}/{version.plan_version_id}/{version.period_id} "
                f"→ батч {version.batch_id}: {'; '.join(problems)}"
            )


def build_calculation_context(connection: Connection, *, year: int) -> CalculationContext:
    """Читает, проверяет и фиксирует данные года для одного набора расчётов.

    Raises:
        YearNotAvailableError: год не настроен в `dim_period`.
        DataStateInconsistentError: неполный календарь или указатель активности нарушает
            инварианты импорта.
    """
    calendar = queries.load_year_calendar(connection, year, STATUS_DATASETS)
    verify_calendar(calendar, year=year)
    periods = calendar.periods
    statuses = calendar.statuses
    actualization = calendar.actualization
    active_versions = queries.load_active_versions(connection, periods)
    verify_active_versions(active_versions)
    january = periods[0]
    balance_batches = [
        version.batch_id
        for version in active_versions
        if version.dataset_type == queries.DATASET_OPENING_BALANCE and version.period_id == january
    ]
    return CalculationContext(
        connection,
        year=year,
        statuses=statuses,
        actualization=actualization,
        active_versions=active_versions,
        plan_version=queries.active_plan_version(connection, year),
        groups=queries.load_groups(connection),
        categories=queries.load_categories(connection),
        opening_balance=queries.opening_balance(connection, year, balance_batches),
        # Доступность лимитов — активная загрузка LIMITS_INPUT именно этого года (D118):
        # снимок факта и указатели других лет её не включают.
        limits=queries.limits_status(
            active=any(
                version.dataset_type == queries.DATASET_LIMITS_INPUT
                and version.period_id == queries.limits_input_period(year)
                for version in active_versions
            )
        ),
    )
