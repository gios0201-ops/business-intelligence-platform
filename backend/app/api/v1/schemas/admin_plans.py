"""Контракт `/api/v1/admin/plan-versions` (этап 12, D85–D90).

`is_active` и `can_activate` вычисляет backend: frontend не выводит активность из порядка
загрузки или применения. Данных батчей, строк плана, сумм и путей хранилища в ответе нет.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.schemas.dashboard import Period
from app.models.dimensions import PLAN_VERSION_STATUSES

PlanVersionStatus = Literal[PLAN_VERSION_STATUSES]  # type: ignore[valid-type]
ActivationBlockReason = Literal["ALREADY_ACTIVE", "NO_APPLIED_DATA"]


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class PlanCoverage(_Strict):
    first_period: Period | None
    last_period: Period | None
    covered_months: int = Field(description="Месяцев года с применёнными данными плана")
    covered_periods: list[Period]
    is_complete: bool = Field(description="Покрыты все 12 месяцев года")
    plan_rows: int = Field(description="Строк плана в применённых данных")


class AdminPlanVersion(_Strict):
    id: int
    year: int
    code: str
    name: str
    status: PlanVersionStatus
    is_active: bool = Field(description="Версию использует Dashboard за этот год")
    activated_at: datetime | None
    activated_by: str | None = Field(description="Email последнего активировавшего")
    coverage: PlanCoverage
    has_applied_data: bool
    can_activate: bool
    activation_block_reason: ActivationBlockReason | None


class AdminPlanVersionList(_Strict):
    years: list[int] = Field(description="Годы календаря (dim_period)")
    items: list[AdminPlanVersion]
