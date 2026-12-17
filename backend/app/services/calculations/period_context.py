"""Семантика периодов: статусы, граница YTD и режимы «Месяц» / «Квартал» / «Весь год».

Единственный источник истины о закрытости периода — `period_data_status` (AR-6).
Наличие строк в фактах ничего не означает: период без записи считается `NO_DATA`.

YTD строится только по **непрерывной** цепочке `CLOSED` от января (D46). Если февраль
закрыт, март открыт, а апрель снова закрыт, то YTD заканчивается февралём: перепрыгнуть
через незакрытый месяц нельзя, иначе итог года будет посчитан по дырявому ряду.

Квартал — три месяца `dim_period.quarter`. Факт берётся только по месяцам квартала со
статусом `OPEN`/`CLOSED`: месяц `NO_DATA` не превращается в ноль и просто не участвует.
План берётся по всем трём месяцам, потому что он существует независимо от статуса факта.
Квартал считается предварительным, если хотя бы один его месяц с фактом открыт.

Контекст периода строится из уже прочитанных статусов (`period_context_from_statuses`),
поэтому внутри `CalculationContext` он не делает запросов к БД.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from sqlalchemy import Connection

from app.services.calculations import queries
from app.services.imports.application.periods import CLOSED, NO_DATA, OPEN

MONTHS_IN_YEAR: Final = 12
QUARTERS_IN_YEAR: Final = 4
MONTHS_IN_QUARTER: Final = 3
DATASET_FIN_FACT: Final = queries.DATASET_FIN_FACT
DATASET_HEADCOUNT_FACT: Final = queries.DATASET_HEADCOUNT_FACT

MODE_YTD: Final = "YTD"
MODE_MONTH: Final = "MONTH"
MODE_QUARTER: Final = "QUARTER"
# Произвольный диапазон месяцев одного года, выбранный пользователем (D140).
MODE_RANGE: Final = "RANGE"


def period_id(year: int, month: int) -> int:
    return year * 100 + month


def year_periods(year: int) -> tuple[int, ...]:
    return tuple(period_id(year, month) for month in range(1, MONTHS_IN_YEAR + 1))


def quarter_months(quarter: int) -> tuple[int, ...]:
    """Номера месяцев квартала: 1 → (1, 2, 3)."""
    if not 1 <= quarter <= QUARTERS_IN_YEAR:
        raise ValueError(f"квартал вне диапазона 1–4: {quarter}")
    first = (quarter - 1) * MONTHS_IN_QUARTER + 1
    return tuple(range(first, first + MONTHS_IN_QUARTER))


def quarter_periods(year: int, quarter: int) -> tuple[int, ...]:
    """Периоды квартала в виде `yyyymm`."""
    return tuple(period_id(year, month) for month in quarter_months(quarter))


def range_periods(year: int, first: int, last: int) -> tuple[int, ...]:
    """Периоды диапазона включительно: `(2026, 4, 7)` → апрель, май, июнь, июль."""
    if not 1 <= first <= MONTHS_IN_YEAR or not 1 <= last <= MONTHS_IN_YEAR:
        raise ValueError(f"месяц вне диапазона 1–12: {first}–{last}")
    if first > last:
        raise ValueError(f"начало диапазона позже конца: {first} > {last}")
    return tuple(period_id(year, month) for month in range(first, last + 1))


def quarter_of(month: int) -> int:
    """Квартал месяца — та же формула, что в `ck_dim_period_quarter`."""
    if not 1 <= month <= MONTHS_IN_YEAR:
        raise ValueError(f"месяц вне диапазона 1–12: {month}")
    return (month - 1) // MONTHS_IN_QUARTER + 1


@dataclass(frozen=True, slots=True)
class PeriodContext:
    """Какие периоды участвуют в расчёте и в каком они состоянии."""

    year: int
    dataset_type: str
    statuses: Mapping[int, str]
    requested_month: int | None = None
    requested_period_id: int | None = None
    requested_period_status: str | None = None
    last_closed_period: int | None = None
    closed_periods_ytd: tuple[int, ...] = ()
    ytd_period_from: int | None = None
    ytd_period_to: int | None = None
    requested_quarter: int | None = None
    requested_periods: tuple[int, ...] = ()
    #: Границы выбранного диапазона `(первый, последний)` — режим `RANGE` (D140).
    requested_range: tuple[int, int] | None = None

    @property
    def mode(self) -> str:
        """Режим расчёта: `MONTH`, `QUARTER`, `RANGE` или `YTD`."""
        if self.requested_range is not None:
            return MODE_RANGE
        if self.requested_quarter is not None:
            return MODE_QUARTER
        return MODE_MONTH if self.requested_month is not None else MODE_YTD

    @property
    def is_quarter(self) -> bool:
        return self.requested_quarter is not None

    @property
    def is_range(self) -> bool:
        """Явно выбранный диапазон месяцев: это не накопленный итог года."""
        return self.requested_range is not None

    @property
    def is_ytd(self) -> bool:
        """Режим «Весь год»: ни месяц, ни квартал, ни диапазон не выбраны."""
        return (
            self.requested_month is None
            and self.requested_quarter is None
            and self.requested_range is None
        )

    @property
    def is_preliminary(self) -> bool:
        """Данные предварительные: показывается открытый месяц."""
        if self.is_quarter or self.is_range:
            return any(self.is_preliminary_period(item) for item in self.fact_periods)
        return self.requested_period_status == OPEN

    @property
    def has_fact(self) -> bool:
        """Есть ли факт, который вообще можно показать."""
        if self.is_ytd:
            return bool(self.closed_periods_ytd)
        if self.is_quarter or self.is_range:
            return bool(self.fact_periods)
        return self.requested_period_status in (OPEN, CLOSED)

    @property
    def full_year_periods(self) -> tuple[int, ...]:
        """12 периодов года: полный годовой план считается по ним."""
        return year_periods(self.year)

    @property
    def fact_periods(self) -> tuple[int, ...]:
        """Периоды, по которым берётся факт в текущем режиме.

        У квартала месяц `NO_DATA` не участвует и не считается нулём: в расчёт идут
        только месяцы со статусом `OPEN` или `CLOSED`.
        """
        if self.is_ytd:
            return self.closed_periods_ytd
        if self.is_quarter or self.is_range:
            return tuple(item for item in self.requested_periods if self.has_fact_in(item))
        if self.requested_period_id is None or not self.has_fact:
            return ()
        return (self.requested_period_id,)

    @property
    def actualization_periods(self) -> tuple[int, ...]:
        """Месяцы, о которых говорит отметка актуальности: те, чьи данные показаны.

        У месяца, квартала и диапазона это запрошенные месяцы. У режима «весь год»
        запрошенных месяцев нет вовсе — показана непрерывная цепочка закрытых месяцев (D46),
        и отметка обязана говорить именно о ней. Иначе за год отметки не было бы совсем.
        """
        return self.requested_periods or self.closed_periods_ytd

    @property
    def plan_periods(self) -> tuple[int, ...]:
        """Периоды, по которым берётся план: у YTD — те же, что и у факта.

        У квартала план берётся по всем трём месяцам: он существует независимо от того,
        собран ли факт, — так же как у выбранного месяца без факта.
        """
        if self.is_ytd:
            return self.closed_periods_ytd
        if self.is_quarter or self.is_range:
            return self.requested_periods
        if self.requested_period_id is None:
            return ()
        return (self.requested_period_id,)

    @property
    def fact_through_period(self) -> int | None:
        """Последний период, по который факт считается окончательным."""
        return self.last_closed_period

    @property
    def ytd_periods(self) -> tuple[int, ...]:
        """Накопленный итог года для выбранного периода (D46).

        Это непрерывная цепочка `CLOSED` от января, обрезанная концом выбранного периода:
        закрытый август → январь–август; открытый сентябрь → январь–август (сентябрь в
        итог не входит); квартал III → цепочка до сентября включительно, то есть снова
        январь–август. Месяц `NO_DATA` и всё после разрыва цепочки не участвуют: через
        незакрытый месяц перепрыгнуть нельзя. В режиме «весь год» — вся цепочка.
        """
        if self.is_ytd or not self.requested_periods:
            return self.closed_periods_ytd
        end = max(self.requested_periods)
        return tuple(item for item in self.closed_periods_ytd if item <= end)

    def status_of(self, period: int) -> str:
        return self.statuses.get(period, NO_DATA)

    def is_preliminary_period(self, period: int) -> bool:
        return self.status_of(period) == OPEN

    def has_fact_in(self, period: int) -> bool:
        return self.status_of(period) in (OPEN, CLOSED)


def closed_chain(statuses: Mapping[int, str], periods: Sequence[int]) -> tuple[int, ...]:
    """Непрерывная цепочка CLOSED от начала года; обрывается на первом незакрытом."""
    chain: list[int] = []
    for period in periods:
        if statuses.get(period, NO_DATA) != CLOSED:
            break
        chain.append(period)
    return tuple(chain)


def period_context_from_statuses(
    *,
    year: int,
    statuses: Mapping[int, str],
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
    dataset_type: str = DATASET_FIN_FACT,
) -> PeriodContext:
    """Контекст периода из прочитанных статусов, без обращения к БД.

    `period_range` — границы выбранного диапазона месяцев одного года (D140); взаимоисключающ
    с `month` и `quarter`.
    """
    if month is not None and not 1 <= month <= MONTHS_IN_YEAR:
        raise ValueError(f"месяц вне диапазона 1–12: {month}")
    if quarter is not None and not 1 <= quarter <= QUARTERS_IN_YEAR:
        raise ValueError(f"квартал вне диапазона 1–4: {quarter}")
    chosen = [
        name
        for name, value in (("month", month), ("quarter", quarter), ("range", period_range))
        if value is not None
    ]
    if len(chosen) > 1:
        raise ValueError(f"режимы периода взаимоисключающие: {', '.join(chosen)}")

    periods = year_periods(year)
    full = {period: statuses.get(period, NO_DATA) for period in periods}
    chain = closed_chain(full, periods)
    requested = period_id(year, month) if month is not None else None
    if period_range is not None:
        requested_periods = range_periods(year, *period_range)
    elif quarter is not None:
        requested_periods = quarter_periods(year, quarter)
    elif requested is not None:
        requested_periods = (requested,)
    else:
        requested_periods = ()

    return PeriodContext(
        year=year,
        dataset_type=dataset_type,
        statuses=full,
        requested_month=month,
        requested_period_id=requested,
        requested_period_status=None if requested is None else full[requested],
        last_closed_period=chain[-1] if chain else None,
        closed_periods_ytd=chain,
        ytd_period_from=chain[0] if chain else None,
        ytd_period_to=chain[-1] if chain else None,
        requested_quarter=quarter,
        requested_periods=requested_periods,
        requested_range=period_range,
    )


def build_period_context(
    connection: Connection,
    *,
    year: int,
    month: int | None = None,
    quarter: int | None = None,
    period_range: tuple[int, int] | None = None,
    dataset_type: str = DATASET_FIN_FACT,
) -> PeriodContext:
    """Контекст периода с чтением статусов из БД (для отдельного использования)."""
    statuses = queries.load_period_statuses(connection, year_periods(year), (dataset_type,))
    return period_context_from_statuses(
        year=year,
        statuses=statuses[dataset_type],
        month=month,
        quarter=quarter,
        period_range=period_range,
        dataset_type=dataset_type,
    )
