"""`/api/v1/admin/plan-versions` — версии плана и явная активация (этап 12, D85–D90).

Только ADMIN; активация — изменяющий запрос под CSRF роутера `/api/v1` (D71). Удаления,
переименования, ручной смены статуса и деактивации нет: вернуть прежний план — значит
активировать прежнюю версию.
"""

from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy import Engine

from app.api.v1.admin_users import ACCESS_RESPONSES, require_admin
from app.api.v1.errors import NO_STORE
from app.api.v1.schemas.admin_plans import AdminPlanVersion, AdminPlanVersionList, PlanCoverage
from app.api.v1.schemas.errors import ErrorResponse
from app.core.database import get_engine
from app.services.auth.service import AuthPrincipal
from app.services.calculations.serialization import period
from app.services.plans.service import PlanVersionItem, PlanVersionService

AdminPrincipal = Annotated[AuthPrincipal, Depends(require_admin)]

router = APIRouter(prefix="/admin/plan-versions", tags=["admin"])


def get_plan_version_service(engine: Annotated[Engine, Depends(get_engine)]) -> PlanVersionService:
    return PlanVersionService(engine)


PlanVersionServiceDep = Annotated[PlanVersionService, Depends(get_plan_version_service)]

ACTIVATE_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    **ACCESS_RESPONSES,
    404: {"model": ErrorResponse, "description": "Версия плана не найдена"},
    409: {"model": ErrorResponse, "description": "У версии нет применённых данных плана"},
}


def _version(item: PlanVersionItem) -> AdminPlanVersion:
    coverage = item.coverage
    return AdminPlanVersion(
        id=item.plan_version_id,
        year=item.year,
        code=item.code,
        name=item.name,
        status=item.status,
        is_active=item.is_active,
        activated_at=item.activated_at,
        activated_by=item.activated_by,
        coverage=PlanCoverage(
            first_period=period(coverage.first_period),
            last_period=period(coverage.last_period),
            covered_months=coverage.covered_months,
            covered_periods=[str(period(value)) for value in coverage.periods],
            is_complete=coverage.is_complete,
            plan_rows=coverage.plan_rows,
        ),
        has_applied_data=item.has_applied_data,
        can_activate=item.can_activate,
        activation_block_reason=item.activation_block_reason,
    )


@router.get(
    "",
    response_model=AdminPlanVersionList,
    summary="Версии плана с покрытием и признаком активности",
    responses=ACCESS_RESPONSES,
)
def list_plan_versions(
    response: Response,
    _: AdminPrincipal,
    service: PlanVersionServiceDep,
    year: Annotated[
        int | None, Query(ge=2000, le=2100, description="Год; без параметра — все годы")
    ] = None,
) -> AdminPlanVersionList:
    versions = service.list_versions(year=year)
    response.headers.update(NO_STORE)
    return AdminPlanVersionList(
        years=list(versions.years), items=[_version(item) for item in versions.items]
    )


@router.post(
    "/{plan_version_id}/activate",
    response_model=AdminPlanVersion,
    summary="Использовать версию плана в Dashboard за её год",
    description=(
        "Одна транзакция: прежняя активная версия года становится `ARCHIVED`, выбранная — "
        "`ACTIVE`, запись аудита `PLAN_VERSION_ACTIVATED`. Повторная активация активной "
        "версии возвращает 200 без изменений и без аудита."
    ),
    responses=ACTIVATE_RESPONSES,
)
def activate_plan_version(
    plan_version_id: Annotated[int, Path(ge=1)],
    response: Response,
    actor: AdminPrincipal,
    service: PlanVersionServiceDep,
) -> AdminPlanVersion:
    item = service.activate(actor, plan_version_id)
    response.headers.update(NO_STORE)
    return _version(item)
