"""Маршруты API v1.

Все маршруты подключаются к этому роутеру: его зависимость `verify_csrf` проверяет каждый
изменяющий запрос (D71). Отдельных роутеров API в обход неё нет.
"""

from fastapi import APIRouter, Depends

from app.api.v1 import (
    admin_imports,
    admin_incidents,
    admin_opening_balance,
    admin_periods,
    admin_plans,
    admin_users,
    auth,
    dashboard,
    finance_details,
    limits,
    periods,
    reference,
)
from app.api.v1.csrf import verify_csrf

router = APIRouter(prefix="/api/v1", dependencies=[Depends(verify_csrf)])
router.include_router(auth.router)
router.include_router(admin_incidents.router)
router.include_router(dashboard.router)
router.include_router(finance_details.router)
router.include_router(limits.router)
router.include_router(reference.router)
router.include_router(periods.router)
router.include_router(admin_users.router)
router.include_router(admin_imports.router)
router.include_router(admin_plans.router)
router.include_router(admin_periods.router)
router.include_router(admin_opening_balance.router)
