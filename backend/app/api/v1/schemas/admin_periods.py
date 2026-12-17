"""Контракт `/api/v1/admin/periods` (фаза 2.1A): статусы периодов факта и их явная смена.

Допустимость действий (`can_close`, `can_reopen`) и последствия для итога с начала года
(`close_effect`, `reopen_effect`) вычисляет backend по тем же правилам, что применяет при
действии и в Dashboard (D46); frontend их не выводит сам.
"""

from datetime import date as datetime_date
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.v1.schemas.admin_imports import MAX_REASON_LENGTH
from app.api.v1.schemas.dashboard import Period, PeriodStatus
from app.models.imports import PERIOD_STATUS_DATASETS

StatusDataset = Literal[PERIOD_STATUS_DATASETS]  # type: ignore[valid-type]
CloseBlockReason = Literal["ALREADY_CLOSED", "NO_DATA"]
ReopenBlockReason = Literal["ALREADY_OPEN", "NO_DATA"]


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class PeriodActionEffect(_Strict):
    ytd_through_before: Period | None = Field(
        description="Последний месяц итога с начала года сейчас (цепочка CLOSED от января)"
    )
    ytd_through_after: Period | None = Field(description="Последний месяц итога после действия")
    enters_ytd: bool = Field(description="Закрываемый месяц войдёт в итог с начала года")
    blocking_period: Period | None = Field(
        description="Первый незакрытый месяц раньше закрываемого: пока он открыт, месяц в итог "
        "не войдёт"
    )
    leaves_ytd: list[Period] = Field(
        description="Месяцы, которые выпадут из итога после переоткрытия (сам месяц и закрытые "
        "после него)"
    )


class PeriodDatasetState(_Strict):
    dataset_type: StatusDataset
    status: PeriodStatus
    changed_at: datetime | None = Field(description="Когда статус менялся в последний раз")
    changed_by: str | None = Field(description="Email того, кто менял статус")
    reason: str | None = Field(description="Причина последней смены статуса")
    can_close: bool
    close_block_reason: CloseBlockReason | None
    can_reopen: bool
    reopen_block_reason: ReopenBlockReason | None
    close_effect: PeriodActionEffect | None
    reopen_effect: PeriodActionEffect | None


class AdminPeriod(_Strict):
    period: Period
    year: int
    month: int
    #: Дата, на которую актуальны данные месяца; null — месяц не актуализировали (D155).
    actualization_date: datetime_date | None
    fin_fact: PeriodDatasetState
    headcount_fact: PeriodDatasetState


class AdminPeriodList(_Strict):
    year: int
    years: list[int] = Field(description="Годы календаря (dim_period)")
    fin_fact_ytd_through: Period | None = Field(
        description="Итог с начала года по финансовому факту заканчивается этим месяцем"
    )
    headcount_fact_ytd_through: Period | None = Field(
        description="Средняя фактическая численность считается по месяцам до этого включительно"
    )
    items: list[AdminPeriod]


class PeriodStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_REASON_LENGTH),
        Field(examples=["Данные месяца сверены с бухгалтерией"]),
    ]


class PeriodStatusChange(_Strict):
    dataset_type: StatusDataset
    period: Period
    from_status: PeriodStatus
    to_status: PeriodStatus
    changed: bool = Field(description="Ложно, если период уже был в нужном статусе")


class ActualizationDateRequest(BaseModel):
    """Ручная простановка даты актуализации выбранным месяцам (D154, D155).

    Набор данных не выбирается: дата принадлежит месяцу целиком.

    Модель не строгая намеренно: дата приходит строкой JSON, и `strict` отверг бы её
    раньше, чем Pydantic успел бы разобрать ISO-формат.
    """

    model_config = ConfigDict(extra="forbid")

    periods: Annotated[list[Period], Field(min_length=1, max_length=12)] = Field(
        description="Месяцы, которым проставляется дата, например ['2026-01', '2026-02']"
    )
    actualization_date: datetime_date = Field(
        description=(
            "Дата, на которую данные этих месяцев считаются актуальными (ISO). Задаётся "
            "человеком: ни дата загрузки, ни текущая дата её не подставляют"
        )
    )


class PeriodActualizationDate(_Strict):
    """Что изменилось: прежние даты по месяцам и новая."""

    selected_periods: list[Period]
    previous_dates: dict[str, datetime_date | None] = Field(
        description="Прежняя дата каждого выбранного месяца; null — даты не было"
    )
    new_date: datetime_date
    changed: bool = Field(description="false — у всех выбранных месяцев уже была эта дата")
