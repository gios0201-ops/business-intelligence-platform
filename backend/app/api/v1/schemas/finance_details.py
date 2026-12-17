"""Контракт `GET /api/v1/finance/details` — детализация факта до строк источника.

Те же правила, что и у Dashboard: деньги — строки с двумя знаками, отсутствие значения —
`null`, модели строгие. Суточной аналитики в контракте нет: `operation_date` отдаётся как
есть, и в текущих данных это всегда первое число месяца.
"""

from app.api.v1.schemas.dashboard import ContractModel, Money, Period, PeriodRefResponse


class FactDetailRowResponse(ContractModel):
    """Строка факта из активной версии данных."""

    period: Period
    operation_date: str
    group_code: str
    group_name: str
    category_code: str
    category_name: str
    site_code: str | None
    site_name: str | None
    amount: Money
    source_ref: str | None
    description: str | None


class FactDetailsFilters(ContractModel):
    group: str | None
    category: str | None


class FactDetailsResponse(ContractModel):
    """Страница детализации: `total` — сколько строк всего при этом фильтре."""

    selected_period: PeriodRefResponse
    total_rows: int
    limit: int
    offset: int
    filters: FactDetailsFilters
    rows: list[FactDetailRowResponse]
