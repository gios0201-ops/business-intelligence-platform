"""Версии плана для администратора: список с покрытием и явная активация (D85–D90).

Состояние активности — только `plan_version.status`; «последняя загруженная» или «последняя
применённая» версия активной не считается. Применение `FIN_PLAN` пишет данные версии и
переключает указатели её периодов, но активной для Dashboard версию делает только
`activate` (D85).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal

from sqlalchemy import Engine, text

from app.services.auth.service import AuthPrincipal, utc_now
from app.services.calculations.context import snapshot_connection
from app.services.plans import activation
from app.services.plans.errors import PlanVersionNotFoundError

MONTHS_IN_YEAR: Final = 12

ActivationBlockReason = Literal["ALREADY_ACTIVE", "NO_APPLIED_DATA"]


@dataclass(frozen=True, slots=True)
class PlanCoverage:
    """Покрытие версии применёнными данными в периодах её года."""

    periods: tuple[int, ...]
    plan_rows: int

    @property
    def first_period(self) -> int | None:
        return self.periods[0] if self.periods else None

    @property
    def last_period(self) -> int | None:
        return self.periods[-1] if self.periods else None

    @property
    def covered_months(self) -> int:
        return len(self.periods)

    @property
    def is_complete(self) -> bool:
        return self.covered_months == MONTHS_IN_YEAR


@dataclass(frozen=True, slots=True)
class PlanVersionItem:
    plan_version_id: int
    year: int
    code: str
    name: str
    status: str
    activated_at: datetime | None
    activated_by: str | None
    coverage: PlanCoverage

    @property
    def is_active(self) -> bool:
        return self.status == activation.ACTIVE

    @property
    def has_applied_data(self) -> bool:
        return self.coverage.covered_months > 0

    @property
    def activation_block_reason(self) -> ActivationBlockReason | None:
        if self.is_active:
            return "ALREADY_ACTIVE"
        if not self.has_applied_data:
            return "NO_APPLIED_DATA"
        return None

    @property
    def can_activate(self) -> bool:
        return self.activation_block_reason is None


@dataclass(frozen=True, slots=True)
class PlanVersionList:
    years: tuple[int, ...]
    items: tuple[PlanVersionItem, ...]


# Покрытие и число строк — подзапросами на версию одним запросом, без N+1.
_VERSIONS_SQL: Final = (
    "SELECT v.plan_version_id, v.year, v.code, v.name, v.status, v.activated_at, "
    "       coalesce(u.email, v.activated_by_email) AS activated_by_email, "
    "       coalesce(coverage.periods, '{}') AS periods, coalesce(plan_rows.total, 0) AS plan_rows "
    "FROM plan_version v "
    "LEFT JOIN app_user u ON u.user_id = v.activated_by "
    "LEFT JOIN LATERAL ("
    "  SELECT array_agg(a.period_id ORDER BY a.period_id) AS periods "
    "  FROM dataset_version_active a WHERE "
    + activation.APPLIED_PERIODS_CONDITION.format(version="v.plan_version_id", year="v.year")
    + ") coverage ON true "
    "LEFT JOIN LATERAL ("
    "  SELECT count(*) AS total FROM dataset_version_active a "
    "  JOIN fact_plan_finance p ON p.import_batch_id = a.batch_id AND p.period_id = a.period_id "
    "  WHERE "
    + activation.APPLIED_PERIODS_CONDITION.format(version="v.plan_version_id", year="v.year")
    + ") plan_rows ON true "
)


def _item(row: Any) -> PlanVersionItem:
    return PlanVersionItem(
        plan_version_id=row.plan_version_id,
        year=row.year,
        code=row.code,
        name=row.name,
        status=row.status,
        activated_at=row.activated_at,
        activated_by=row.activated_by_email,
        coverage=PlanCoverage(periods=tuple(row.periods), plan_rows=int(row.plan_rows)),
    )


class PlanVersionService:
    def __init__(self, engine: Engine, *, clock: Callable[[], datetime] = utc_now) -> None:
        self._engine = engine
        self._clock = clock

    def list_versions(self, *, year: int | None = None) -> PlanVersionList:
        """Версии года (или всех лет) и годы календаря — два запроса в одном снимке."""
        where = "WHERE v.year = :year " if year is not None else ""
        with snapshot_connection(self._engine) as connection:
            rows = connection.execute(
                text(f"{_VERSIONS_SQL}{where}ORDER BY v.year DESC, v.code"), {"year": year}
            ).all()
            years = connection.execute(
                text("SELECT DISTINCT year FROM dim_period ORDER BY year")
            ).scalars()
            return PlanVersionList(years=tuple(years), items=tuple(_item(row) for row in rows))

    def get_version(self, plan_version_id: int) -> PlanVersionItem:
        with snapshot_connection(self._engine) as connection:
            row = connection.execute(
                text(f"{_VERSIONS_SQL}WHERE v.plan_version_id = :id"), {"id": plan_version_id}
            ).one_or_none()
        if row is None:
            raise PlanVersionNotFoundError(plan_version_id)
        return _item(row)

    def activate(self, actor: AuthPrincipal, plan_version_id: int) -> PlanVersionItem:
        """Явная активация ADMIN; повторная активация активной версии ничего не меняет."""
        with self._engine.begin() as connection:
            activation.activate_plan_version(
                connection,
                plan_version_id,
                changed_by=actor.user_id,
                occurred_at=self._clock(),
            )
        return self.get_version(plan_version_id)
