"""Контракт `/api/v1/admin/opening-balance` (фаза 2.2A): активный начальный остаток года и его
подтверждение.

`can_confirm` и причину запрета вычисляет backend. Сумма — рубли строкой (D48), как в Dashboard.
"""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.v1.schemas.admin_imports import MAX_REASON_LENGTH
from app.api.v1.schemas.dashboard import Money

ConfirmBlockReason = Literal["ALREADY_CONFIRMED"]


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class OpeningBalanceSite(_Strict):
    site_code: str | None = Field(description="Площадка; `null` — остаток по организации в целом")
    site_name: str | None
    amount: Money


class OpeningBalanceConfirmation(_Strict):
    confirmed_at: datetime
    confirmed_by: str | None = Field(description="Email подтвердившего администратора")
    reason: str | None


class ActiveOpeningBalance(_Strict):
    year: int
    balance_date: date
    amount: Money = Field(description="Сумма остатка на дату, рубли")
    is_confirmed: bool
    source_ref: str | None = Field(description="Происхождение значения, если записано")
    batch_id: int = Field(description="Загрузка, чьё значение сейчас активно")
    version_no: int
    original_filename: str | None
    applied_at: datetime | None
    applied_by: str | None
    items: list[OpeningBalanceSite]
    confirmation: OpeningBalanceConfirmation | None = Field(
        description="Последнее подтверждение этой загрузки по журналу аудита"
    )
    can_confirm: bool
    confirm_block_reason: ConfirmBlockReason | None


class OpeningBalanceOverview(_Strict):
    year: int
    years: list[int] = Field(description="Годы календаря (dim_period)")
    balance: ActiveOpeningBalance | None = Field(
        description="`null` — у года нет применённого начального остатка"
    )


class OpeningBalanceConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: Annotated[
        int,
        Field(ge=1, description="Загрузка, которую подтверждают; должна быть активной"),
    ]
    reason: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_REASON_LENGTH),
        Field(examples=["Сверено с файлом экономистов"]),
    ]


class OpeningBalanceConfirmResult(OpeningBalanceOverview):
    changed: bool = Field(description="Ложно, если остаток уже был подтверждён")
