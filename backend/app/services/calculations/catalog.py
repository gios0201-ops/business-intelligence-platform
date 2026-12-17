"""Каталог периодов: какие месяцы есть в календаре и есть ли за них факт.

Нужен клиенту, чтобы предложить период сравнения из реально существующих, а не из
жёсткого списка: календарь берётся из `dim_period`, состояние — из статусов `FIN_FACT`
одним запросом. Семантика «есть факт» та же, что в расчётах: `OPEN` или `CLOSED`;
месяц без записи статуса — `NO_DATA`, и нулём он не становится.
"""

from dataclasses import dataclass

from sqlalchemy import Connection

from app.services.calculations import queries
from app.services.imports.application.periods import CLOSED, OPEN


@dataclass(frozen=True, slots=True)
class CatalogPeriod:
    """Месяц календаря с состоянием факта."""

    period_id: int
    year: int
    month: int
    quarter: int
    status: str

    @property
    def has_fact(self) -> bool:
        return self.status in (OPEN, CLOSED)


@dataclass(frozen=True, slots=True)
class PeriodCatalog:
    """Все месяцы календаря по возрастанию; состояние — по набору `dataset_type`."""

    dataset_type: str
    periods: tuple[CatalogPeriod, ...]

    @property
    def years(self) -> tuple[int, ...]:
        return tuple(sorted({item.year for item in self.periods}))


def period_catalog(connection: Connection) -> PeriodCatalog:
    """Каталог периодов по состоянию финансового факта."""
    rows = queries.load_period_catalog(connection, queries.DATASET_FIN_FACT)
    return PeriodCatalog(
        dataset_type=queries.DATASET_FIN_FACT,
        periods=tuple(
            CatalogPeriod(
                period_id=row.period_id,
                year=row.year,
                month=row.month,
                quarter=row.quarter,
                status=row.status,
            )
            for row in rows
        ),
    )
