"""Публичный контракт ответа `GET /api/v1/reference` — «Справка» (2.5E, D143).

Значения формирует `app.services.calculations.serialization`; модели здесь проверяют их и
описывают в OpenAPI. Деньги и проценты — строки с двумя знаками (D48), отсутствие значения —
`null`, а не ноль (D45). Метаданные периода — те же, что у Dashboard: режим, состав месяцев
и их статусы описываются один раз и одинаково.

Модели строгие (`strict`, `extra="forbid"`): лишнее или переименованное поле — ошибка
сервера, а не молча изменившийся контракт.
"""

from typing import Literal

from app.api.v1.schemas.dashboard import ContractModel, DashboardMeta, Money, Percent

SectionKind = Literal["INCOME", "EXPENSES"]


class ReferenceLine(ContractModel):
    """Статья состава: сумма факта и доля от итога раздела."""

    code: str
    name: str
    amount: Money | None
    share_pct: Percent | None


class ReferenceGroup(ContractModel):
    """Группа справочника: сумма, доля от итога раздела и полный состав статей."""

    code: str
    name: str
    amount: Money | None
    share_pct: Percent | None
    items: list[ReferenceLine]


class ReferenceSection(ContractModel):
    """Раздел Справки: итог и группы. Итог — знаменатель всех долей раздела."""

    kind: SectionKind
    total: Money | None
    groups: list[ReferenceGroup]


class ReferenceResponse(ContractModel):
    meta: DashboardMeta
    income: ReferenceSection
    expenses: ReferenceSection
