"""Периоды для администратора: статусы факта по месяцам и явное закрытие / переоткрытие.

Второго механизма статусов здесь нет. Переходы, блокировка набора, `period_status_log` и
аудит `PERIOD_CLOSED` / `PERIOD_REOPENED` — существующие (`application.periods`,
`ImportService.change_period_status`, те же, что у CLI). Сервис только читает статусы для
экрана и вызывает ту же операцию от имени администратора.

Последствия действия для итога с начала года считаются тем же правилом, что и в Dashboard, —
непрерывной цепочкой `CLOSED` от января (`closed_chain`, D46). Средняя фактическая численность
берёт ту же цепочку набора `HEADCOUNT_FACT` (D49). Правила порядка закрытия здесь не
добавляются: закрыть месяц после незакрытого можно, но он не войдёт в итог, пока не закрыты
предыдущие, — экран об этом предупреждает.
"""

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Final

from sqlalchemy import Engine, text

from app.core.config import Settings
from app.models.imports import PERIOD_STATUS_DATASETS
from app.services.auth.audit import write_audit
from app.services.auth.service import AuthPrincipal, utc_now
from app.services.calculations.context import snapshot_connection
from app.services.calculations.errors import YearNotAvailableError
from app.services.calculations.period_context import closed_chain
from app.services.imports.application import periods, storage
from app.services.imports.application.import_service import ImportService, build_limits

logger = logging.getLogger(__name__)

STATUS_DATASETS: Final = PERIOD_STATUS_DATASETS


class PeriodWithoutDataError(periods.PeriodStatusError):
    """В месяце нет данных: актуализировать нечего."""

    def __init__(self, missing: Sequence[int]) -> None:
        super().__init__(f"в периодах {list(missing)} нет данных")
        self.missing = tuple(missing)


class PeriodNotFoundError(LookupError):
    """Периода нет в календаре (`dim_period`)."""

    def __init__(self, period_id: int) -> None:
        super().__init__(f"период {period_id} отсутствует в dim_period")
        self.period_id = period_id


@dataclass(frozen=True, slots=True)
class ActionEffect:
    """Итог с начала года (цепочка `CLOSED` от января) до и после действия."""

    period_id: int
    chain_before: tuple[int, ...]
    chain_after: tuple[int, ...]
    # Первый незакрытый месяц года раньше закрываемого: из-за него закрываемый месяц в итог
    # не войдёт. Для переоткрытия — `None`.
    blocking_period: int | None

    @property
    def enters_chain(self) -> bool:
        return self.period_id in self.chain_after and self.period_id not in self.chain_before

    @property
    def leaves_chain(self) -> tuple[int, ...]:
        """Месяцы, выпадающие из итога; при переоткрытии — сам месяц и закрытые после него."""
        after = set(self.chain_after)
        return tuple(item for item in self.chain_before if item not in after)


@dataclass(frozen=True, slots=True)
class DatasetPeriodState:
    """Статус периода одного набора и доступные явные действия."""

    dataset_type: str
    period_id: int
    status: str
    changed_at: datetime | None
    changed_by: str | None
    reason: str | None
    close_block_reason: periods.CloseBlockReason | None
    reopen_block_reason: periods.ReopenBlockReason | None
    close_effect: ActionEffect | None
    reopen_effect: ActionEffect | None

    @property
    def can_close(self) -> bool:
        return self.close_block_reason is None

    @property
    def can_reopen(self) -> bool:
        return self.reopen_block_reason is None


@dataclass(frozen=True, slots=True)
class PeriodRow:
    period_id: int
    year: int
    month: int
    states: Mapping[str, DatasetPeriodState]
    #: Дата, на которую актуальны данные месяца; пусто — месяц не актуализировали (D155).
    actualization_date: date | None


@dataclass(frozen=True, slots=True)
class PeriodOverview:
    year: int
    years: tuple[int, ...]
    chains: Mapping[str, tuple[int, ...]]
    rows: tuple[PeriodRow, ...]


# Годы календаря и признак «в году есть открытый или закрытый месяц» — для года по умолчанию.
_YEARS_SQL: Final = text(
    "SELECT p.year, coalesce(bool_or(s.status IN ('OPEN', 'CLOSED')), false) AS has_status "
    "FROM dim_period p "
    "LEFT JOIN period_data_status s "
    "  ON s.period_id = p.period_id AND s.dataset_type = ANY(:datasets) "
    "GROUP BY p.year ORDER BY p.year"
)

# Все месяцы года × наборы со статусами: отсутствие строки статуса — NO_DATA (AR-6).
_STATUSES_SQL: Final = text(
    "SELECT p.period_id, p.year, p.month, d.dataset_type, s.status, s.changed_at, s.reason, "
    "       coalesce(u.email, s.changed_by_email) AS changed_by, a.actualization_date "
    "FROM dim_period p "
    "CROSS JOIN unnest(CAST(:datasets AS text[])) AS d(dataset_type) "
    "LEFT JOIN period_data_status s "
    "  ON s.period_id = p.period_id AND s.dataset_type = d.dataset_type "
    "LEFT JOIN app_user u ON u.user_id = s.changed_by "
    "LEFT JOIN period_actualization a ON a.period_id = p.period_id "
    "WHERE p.year = :year "
    "ORDER BY p.period_id, d.dataset_type"
)


def _default_year(years: Sequence[Any], today: datetime) -> int:
    """Последний год с открытым или закрытым месяцем; иначе текущий, иначе последний в календаре."""
    with_status = [row.year for row in years if row.has_status]
    if with_status:
        return max(with_status)
    calendar = [row.year for row in years]
    return today.year if today.year in calendar else max(calendar)


def action_effect(
    statuses: Mapping[int, str], year_periods: Sequence[int], period_id: int, to_status: str
) -> ActionEffect:
    """Итог с начала года до и после смены статуса одного месяца — правилом D46."""
    after = {**statuses, period_id: to_status}
    blocking = None
    if to_status == periods.CLOSED:
        blocking = next(
            (
                item
                for item in year_periods
                if item < period_id and statuses.get(item, periods.NO_DATA) != periods.CLOSED
            ),
            None,
        )
    return ActionEffect(
        period_id=period_id,
        chain_before=closed_chain(statuses, year_periods),
        chain_after=closed_chain(after, year_periods),
        blocking_period=blocking,
    )


def _state(
    row: Any, statuses: Mapping[int, str], year_periods: Sequence[int]
) -> DatasetPeriodState:
    status = row.status or periods.NO_DATA
    close_reason = periods.close_block_reason(status)
    reopen_reason = periods.reopen_block_reason(status)
    return DatasetPeriodState(
        dataset_type=row.dataset_type,
        period_id=row.period_id,
        status=status,
        changed_at=row.changed_at,
        changed_by=row.changed_by,
        reason=row.reason,
        close_block_reason=close_reason,
        reopen_block_reason=reopen_reason,
        close_effect=(
            action_effect(statuses, year_periods, row.period_id, periods.CLOSED)
            if close_reason is None
            else None
        ),
        reopen_effect=(
            action_effect(statuses, year_periods, row.period_id, periods.OPEN)
            if reopen_reason is None
            else None
        ),
    )


class PeriodAdminService:
    def __init__(
        self, engine: Engine, imports: ImportService, *, clock: Callable[[], datetime] = utc_now
    ) -> None:
        self._engine = engine
        self._imports = imports
        self._clock = clock

    @classmethod
    def from_settings(cls, engine: Engine, settings: Settings) -> "PeriodAdminService":
        file_storage = storage.LocalFileStorage(settings.import_storage_dir)
        return cls(engine, ImportService(engine, file_storage, build_limits(settings)))

    def overview(self, year: int | None = None) -> PeriodOverview:
        """Статусы месяцев года по наборам факта — два запроса в одном снимке.

        Raises:
            YearNotAvailableError: года нет в календаре.
        """
        datasets = list(STATUS_DATASETS)
        with snapshot_connection(self._engine) as connection:
            years = connection.execute(_YEARS_SQL, {"datasets": datasets}).all()
            calendar = tuple(row.year for row in years)
            if year is None and calendar:
                year = _default_year(years, self._clock())
            if year is None or year not in calendar:
                raise YearNotAvailableError(year if year is not None else self._clock().year)
            rows = connection.execute(_STATUSES_SQL, {"datasets": datasets, "year": year}).all()

        year_periods = tuple(sorted({row.period_id for row in rows}))
        statuses: dict[str, dict[int, str]] = {dataset: {} for dataset in datasets}
        for row in rows:
            statuses[row.dataset_type][row.period_id] = row.status or periods.NO_DATA

        by_period: dict[int, dict[str, DatasetPeriodState]] = {}
        months: dict[int, int] = {}
        dates: dict[int, date | None] = {}
        for row in rows:
            months[row.period_id] = row.month
            dates[row.period_id] = row.actualization_date
            by_period.setdefault(row.period_id, {})[row.dataset_type] = _state(
                row, statuses[row.dataset_type], year_periods
            )
        return PeriodOverview(
            year=year,
            years=calendar,
            chains={dataset: closed_chain(statuses[dataset], year_periods) for dataset in datasets},
            rows=tuple(
                PeriodRow(
                    period_id=period_id,
                    year=year,
                    month=months[period_id],
                    states=states,
                    actualization_date=dates.get(period_id),
                )
                for period_id, states in sorted(by_period.items())
            ),
        )

    def set_actualization_date(
        self,
        actor: AuthPrincipal,
        period_ids: Sequence[int],
        *,
        value: date,
    ) -> periods.ActualizationChange:
        """Ставит дату актуализации выбранным месяцам без повторной загрузки данных (D154).

        Дата принадлежит месяцу целиком (D155): набор данных выбирать не нужно. Меняется
        только запись в `period_actualization` и пишется аудит — бизнес-строки, указатели
        версий, журнал версий, номера версий и статусы периодов не затрагиваются.

        Закрытый период это действие не блокирует: дата — отметка о данных, а не сами данные,
        и проставить её задним числом можно, не переоткрывая месяц. Статус остаётся прежним.

        Все выбранные месяцы обновляются одной транзакцией: если хотя бы один недопустим,
        не меняется ничего. Повторная простановка той же даты ничего не меняет и аудит не
        пишет.

        Raises:
            PeriodNotFoundError: месяца нет в календаре.
            PeriodWithoutDataError: в месяце нет данных факта — датировать нечего.
        """
        chosen = tuple(sorted(set(period_ids)))
        if not chosen:
            raise PeriodWithoutDataError(())
        with self._engine.begin() as connection:
            known = {
                row.period_id
                for row in connection.execute(
                    text("SELECT period_id FROM dim_period WHERE period_id = ANY(:periods)"),
                    {"periods": list(chosen)},
                )
            }
            unknown = [period_id for period_id in chosen if period_id not in known]
            if unknown:
                raise PeriodNotFoundError(unknown[0])
            with_data = {
                row.period_id
                for row in connection.execute(
                    text(
                        "SELECT DISTINCT period_id FROM period_data_status "
                        "WHERE period_id = ANY(:periods) AND status <> :no_data"
                    ),
                    {"periods": list(chosen), "no_data": periods.NO_DATA},
                )
            }
            empty = [period_id for period_id in chosen if period_id not in with_data]
            if empty:
                raise PeriodWithoutDataError(empty)
            current = periods.actualization_dates(connection, chosen)
            if all(before == value for before in current.values()):
                # Ничего не меняется: ни записи, ни события аудита.
                return periods.ActualizationChange(
                    new_value=value,
                    previous=tuple((period_id, current[period_id]) for period_id in chosen),
                )
            actor_id = self._imports.resolve_actor(connection, actor.email)
            change = periods.set_actualization_date(
                connection,
                period_ids=chosen,
                value=value,
                changed_by=actor_id,
            )
            write_audit(
                connection,
                occurred_at=self._clock(),
                action=periods.ACTUALIZATION_AUDIT_ACTION,
                entity="period_actualization",
                entity_id=None,
                user_id=actor_id,
                payload={
                    "periods": list(chosen),
                    "previous_dates": {
                        str(period_id): None if before is None else before.isoformat()
                        for period_id, before in change.previous
                    },
                    "new_date": value.isoformat(),
                    # Дату проставили отдельным действием, а не применением загрузки (D154).
                    "source": "MANUAL_ADMIN",
                },
            )
        logger.info(
            "period actualization date set: periods=%s changed=%s",
            list(chosen),
            len(change.changed_periods),
        )
        return change

    def change_status(
        self,
        actor: AuthPrincipal,
        dataset_type: str,
        period_id: int,
        *,
        to_status: str,
        reason: str,
    ) -> periods.PeriodChange:
        """Закрытие или переоткрытие периода той же операцией, что у CLI, с аудитом.

        Raises:
            PeriodNotFoundError: периода нет в календаре.
            periods.PeriodTransitionError: переход из текущего статуса недопустим.
        """
        with self._engine.connect() as connection:
            known = connection.execute(
                text("SELECT 1 FROM dim_period WHERE period_id = :period_id"),
                {"period_id": period_id},
            ).scalar_one_or_none()
        if known is None:
            raise PeriodNotFoundError(period_id)
        change = self._imports.change_period_status(
            dataset_type,
            period_id,
            to_status=to_status,
            reason=reason,
            actor_email=actor.email,
        )
        # Причина — текст пользователя: она в аудите, а не в журнале приложения (D101).
        logger.info(
            "period status %s: dataset=%s period=%s %s -> %s",
            "changed" if change.changed else "unchanged",
            dataset_type,
            period_id,
            change.from_status,
            change.to_status,
        )
        return change
