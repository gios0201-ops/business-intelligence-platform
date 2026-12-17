"""`/api/v1/admin/periods` — статусы периодов факта и их закрытие / переоткрытие (фаза 2.1A).

Только ADMIN; действия — изменяющие запросы под CSRF роутера `/api/v1` (D71). Правила
переходов, журнал статусов и аудит — существующие (`application.periods`, те же, что у CLI);
API правил не повторяет, а только сообщает их итог.
"""

from typing import Annotated, Any, Final, cast

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy import Engine

from app.api.v1.admin_users import ACCESS_RESPONSES, require_admin
from app.api.v1.errors import NO_STORE
from app.api.v1.schemas.admin_periods import (
    ActualizationDateRequest,
    AdminPeriod,
    AdminPeriodList,
    PeriodActionEffect,
    PeriodActualizationDate,
    PeriodDatasetState,
    PeriodStatus,
    PeriodStatusChange,
    PeriodStatusRequest,
    StatusDataset,
)
from app.api.v1.schemas.dashboard import PERIOD_PATTERN
from app.api.v1.schemas.errors import ErrorResponse
from app.api.v1.security import SettingsDep
from app.core.database import get_engine
from app.services.auth.service import AuthPrincipal
from app.services.calculations.serialization import period as period_text
from app.services.imports.admin.periods import (
    ActionEffect,
    PeriodAdminService,
    PeriodRow,
)
from app.services.imports.admin.periods import (
    DatasetPeriodState as StateItem,
)
from app.services.imports.application.periods import CLOSED, OPEN

AdminPrincipal = Annotated[AuthPrincipal, Depends(require_admin)]
PeriodPath = Annotated[str, Path(pattern=PERIOD_PATTERN, examples=["2026-09"])]

router = APIRouter(prefix="/admin/periods", tags=["admin"])


def get_period_admin_service(
    engine: Annotated[Engine, Depends(get_engine)], settings: SettingsDep
) -> PeriodAdminService:
    return PeriodAdminService.from_settings(engine, settings)


PeriodAdminServiceDep = Annotated[PeriodAdminService, Depends(get_period_admin_service)]

LIST_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    **ACCESS_RESPONSES,
    404: {"model": ErrorResponse, "description": "Года нет в календаре"},
}

CHANGE_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    **ACCESS_RESPONSES,
    404: {"model": ErrorResponse, "description": "Периода нет в календаре"},
    409: {"model": ErrorResponse, "description": "Переход из текущего статуса недопустим"},
}


def _period_id(value: str) -> int:
    year, month = value.split("-")
    return int(year) * 100 + int(month)


def _effect(effect: ActionEffect | None) -> PeriodActionEffect | None:
    if effect is None:
        return None
    return PeriodActionEffect(
        ytd_through_before=period_text(effect.chain_before[-1] if effect.chain_before else None),
        ytd_through_after=period_text(effect.chain_after[-1] if effect.chain_after else None),
        enters_ytd=effect.enters_chain,
        blocking_period=period_text(effect.blocking_period),
        leaves_ytd=[str(period_text(item)) for item in effect.leaves_chain],
    )


def _state(item: StateItem) -> PeriodDatasetState:
    return PeriodDatasetState(
        dataset_type=item.dataset_type,
        status=cast(PeriodStatus, item.status),
        changed_at=item.changed_at,
        changed_by=item.changed_by,
        reason=item.reason,
        can_close=item.can_close,
        close_block_reason=item.close_block_reason,
        can_reopen=item.can_reopen,
        reopen_block_reason=item.reopen_block_reason,
        close_effect=_effect(item.close_effect),
        reopen_effect=_effect(item.reopen_effect),
    )


def _period(row: PeriodRow) -> AdminPeriod:
    return AdminPeriod(
        period=str(period_text(row.period_id)),
        year=row.year,
        month=row.month,
        actualization_date=row.actualization_date,
        fin_fact=_state(row.states["FIN_FACT"]),
        headcount_fact=_state(row.states["HEADCOUNT_FACT"]),
    )


def _last(chain: tuple[int, ...]) -> str | None:
    return period_text(chain[-1]) if chain else None


@router.get(
    "",
    response_model=AdminPeriodList,
    summary="Статусы месяцев года по финансовому факту и численности",
    responses=LIST_RESPONSES,
)
def list_periods(
    response: Response,
    _: AdminPrincipal,
    service: PeriodAdminServiceDep,
    year: Annotated[
        int | None,
        Query(ge=2000, le=2100, description="Год; без параметра — последний год с данными"),
    ] = None,
) -> AdminPeriodList:
    overview = service.overview(year)
    response.headers.update(NO_STORE)
    return AdminPeriodList(
        year=overview.year,
        years=list(overview.years),
        fin_fact_ytd_through=_last(overview.chains["FIN_FACT"]),
        headcount_fact_ytd_through=_last(overview.chains["HEADCOUNT_FACT"]),
        items=[_period(row) for row in overview.rows],
    )


def _change(
    service: PeriodAdminService,
    actor: AuthPrincipal,
    dataset_type: str,
    period: str,
    *,
    to_status: str,
    reason: str,
) -> PeriodStatusChange:
    change = service.change_status(
        actor, dataset_type, _period_id(period), to_status=to_status, reason=reason
    )
    return PeriodStatusChange(
        dataset_type=dataset_type,
        period=period,
        from_status=cast(PeriodStatus, change.from_status),
        to_status=cast(PeriodStatus, change.to_status),
        changed=change.changed,
    )


@router.post(
    "/actualization-date",
    response_model=PeriodActualizationDate,
    summary="Проставить дату актуализации выбранным месяцам",
    description=(
        "Отдельное действие администратора (D154): меняется только отметка о том, на какую "
        "дату данные месяца считаются актуальными. Набор данных не выбирается — дата "
        "принадлежит месяцу целиком (D155). Бизнес-строки, версии, номера версий и статусы "
        "периодов не затрагиваются, закрытый месяц переоткрывать не нужно: отметка не "
        "является изменением данных. Все выбранные месяцы обновляются одной транзакцией: "
        "недопустимый месяц отменяет операцию целиком. Повторная простановка той же даты — "
        "200 с `changed = false` без записи в аудит. Месяц без данных отклоняется "
        "(409 `PERIOD_STATUS_CONFLICT`). Обычное применение загрузки ставит дату само "
        "(D156) — это действие нужно, чтобы её исправить или проставить задним числом."
    ),
    responses=CHANGE_RESPONSES,
)
def set_actualization_date(
    body: ActualizationDateRequest,
    response: Response,
    actor: AdminPrincipal,
    service: PeriodAdminServiceDep,
) -> PeriodActualizationDate:
    change = service.set_actualization_date(
        actor,
        [_period_id(period) for period in body.periods],
        value=body.actualization_date,
    )
    response.headers.update(NO_STORE)
    return PeriodActualizationDate(
        selected_periods=[str(period_text(period_id)) for period_id, _ in change.previous],
        previous_dates={
            str(period_text(period_id)): before for period_id, before in change.previous
        },
        new_date=change.new_value,
        changed=bool(change.changed_periods),
    )


@router.post(
    "/{dataset_type}/{period}/close",
    response_model=PeriodStatusChange,
    summary="Закрыть период: данные месяца считаются окончательными",
    description=(
        "`OPEN → CLOSED`, причина обязательна. Журнал статусов и аудит `PERIOD_CLOSED` пишутся "
        "в той же транзакции. Повторное закрытие закрытого периода — 200 с `changed = false` "
        "без записей; период без данных закрыть нельзя (409 `PERIOD_STATUS_CONFLICT`)."
    ),
    responses=CHANGE_RESPONSES,
)
def close_period(
    dataset_type: StatusDataset,
    period: PeriodPath,
    body: PeriodStatusRequest,
    response: Response,
    actor: AdminPrincipal,
    service: PeriodAdminServiceDep,
) -> PeriodStatusChange:
    result = _change(service, actor, dataset_type, period, to_status=CLOSED, reason=body.reason)
    response.headers.update(NO_STORE)
    return result


@router.post(
    "/{dataset_type}/{period}/reopen",
    response_model=PeriodStatusChange,
    summary="Переоткрыть закрытый период",
    description=(
        "`CLOSED → OPEN`, причина обязательна; аудит `PERIOD_REOPENED`. Повторное переоткрытие "
        "открытого периода — 200 с `changed = false`; период без данных не переоткрывается "
        "(409 `PERIOD_STATUS_CONFLICT`): он откроется применением загрузки."
    ),
    responses=CHANGE_RESPONSES,
)
def reopen_period(
    dataset_type: StatusDataset,
    period: PeriodPath,
    body: PeriodStatusRequest,
    response: Response,
    actor: AdminPrincipal,
    service: PeriodAdminServiceDep,
) -> PeriodStatusChange:
    result = _change(service, actor, dataset_type, period, to_status=OPEN, reason=body.reason)
    response.headers.update(NO_STORE)
    return result
