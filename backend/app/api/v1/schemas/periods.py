"""Контракт `GET /api/v1/periods` — календарь периодов с состоянием факта.

Клиент выбирает период сравнения только из существующих месяцев и видит, за какие
из них факта нет: такие месяцы не скрываются и не превращаются в ноль.
"""

from app.api.v1.schemas.dashboard import ContractModel, Period, PeriodStatus


class CatalogMonthResponse(ContractModel):
    period: Period
    month: int
    quarter: int
    status: PeriodStatus
    has_fact: bool


class CatalogYearResponse(ContractModel):
    year: int
    has_fact: bool
    months: list[CatalogMonthResponse]


class PeriodCatalogResponse(ContractModel):
    """Годы календаря по возрастанию; состояние — по набору `dataset_type` (`FIN_FACT`)."""

    dataset_type: str
    years: list[CatalogYearResponse]
