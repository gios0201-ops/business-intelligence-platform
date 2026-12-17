"""`/api/v1/admin/opening-balance` — начальный остаток года и его подтверждение (фаза 2.2A).

Только ADMIN; подтверждение — изменяющий запрос под CSRF роутера `/api/v1` (D71). Сумму и дату
API не меняет: подтверждение фиксирует текущее значение загрузки как проверенное.
"""

from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import Engine

from app.api.v1.admin_users import ACCESS_RESPONSES, require_admin
from app.api.v1.errors import NO_STORE
from app.api.v1.schemas.admin_opening_balance import (
    ActiveOpeningBalance,
    OpeningBalanceConfirmation,
    OpeningBalanceConfirmRequest,
    OpeningBalanceConfirmResult,
    OpeningBalanceOverview,
    OpeningBalanceSite,
)
from app.api.v1.schemas.errors import ErrorResponse
from app.core.database import get_engine
from app.services.auth.service import AuthPrincipal
from app.services.calculations.serialization import money
from app.services.imports.admin import opening_balance as service_module
from app.services.imports.admin.opening_balance import OpeningBalanceAdminService

AdminPrincipal = Annotated[AuthPrincipal, Depends(require_admin)]

router = APIRouter(prefix="/admin/opening-balance", tags=["admin"])


def get_opening_balance_service(
    engine: Annotated[Engine, Depends(get_engine)],
) -> OpeningBalanceAdminService:
    return OpeningBalanceAdminService(engine)


OpeningBalanceServiceDep = Annotated[
    OpeningBalanceAdminService, Depends(get_opening_balance_service)
]

READ_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    **ACCESS_RESPONSES,
    404: {"model": ErrorResponse, "description": "Года нет в календаре"},
}

CONFIRM_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    **ACCESS_RESPONSES,
    404: {"model": ErrorResponse, "description": "Загрузки начального остатка нет"},
    409: {"model": ErrorResponse, "description": "Загрузка не является активным остатком"},
}


def _balance(item: service_module.ActiveOpeningBalance | None) -> ActiveOpeningBalance | None:
    if item is None:
        return None
    confirmation = item.confirmation
    return ActiveOpeningBalance(
        year=item.year,
        balance_date=item.balance_date,
        amount=str(money(item.amount)),
        is_confirmed=item.is_confirmed,
        source_ref=item.source_ref,
        batch_id=item.batch_id,
        version_no=item.version_no,
        original_filename=item.original_filename,
        applied_at=item.applied_at,
        applied_by=item.applied_by,
        items=[
            OpeningBalanceSite(
                site_code=site.site_code, site_name=site.site_name, amount=str(money(site.amount))
            )
            for site in item.items
        ],
        confirmation=(
            None
            if confirmation is None
            else OpeningBalanceConfirmation(
                confirmed_at=confirmation.confirmed_at,
                confirmed_by=confirmation.confirmed_by,
                reason=confirmation.reason,
            )
        ),
        can_confirm=item.can_confirm,
        confirm_block_reason=item.confirm_block_reason,
    )


@router.get(
    "",
    response_model=OpeningBalanceOverview,
    summary="Активный начальный остаток года",
    responses=READ_RESPONSES,
)
def read_opening_balance(
    response: Response,
    _: AdminPrincipal,
    service: OpeningBalanceServiceDep,
    year: Annotated[
        int | None,
        Query(ge=2000, le=2100, description="Год; без параметра — последний год с остатком"),
    ] = None,
) -> OpeningBalanceOverview:
    overview = service.overview(year)
    response.headers.update(NO_STORE)
    return OpeningBalanceOverview(
        year=overview.year, years=list(overview.years), balance=_balance(overview.balance)
    )


@router.post(
    "/confirm",
    response_model=OpeningBalanceConfirmResult,
    summary="Подтвердить активный начальный остаток",
    description=(
        "`is_confirmed: false → true` у строк загрузки `batch_id`, если она сейчас активный "
        "остаток своего года; сумма и дата не меняются. Аудит `OPENING_BALANCE_CONFIRMED` — в "
        "той же транзакции. Повторное подтверждение — 200 с `changed = false` без аудита. "
        "Новая загрузка остатка снова будет не подтверждена."
    ),
    responses=CONFIRM_RESPONSES,
)
def confirm_opening_balance(
    body: OpeningBalanceConfirmRequest,
    response: Response,
    actor: AdminPrincipal,
    service: OpeningBalanceServiceDep,
) -> OpeningBalanceConfirmResult:
    changed, overview = service.confirm(actor, body.batch_id, reason=body.reason)
    response.headers.update(NO_STORE)
    return OpeningBalanceConfirmResult(
        year=overview.year,
        years=list(overview.years),
        balance=_balance(overview.balance),
        changed=changed,
    )
