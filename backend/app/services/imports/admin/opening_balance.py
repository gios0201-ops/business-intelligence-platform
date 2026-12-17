"""Начальный остаток для администратора: активное значение года и его подтверждение (фаза 2.2A).

Подтверждение относится к конкретной применённой загрузке `OPENING_BALANCE` — той, что сейчас
активна для января года (`dataset_version_active`), — а не к дате навсегда. Сумма и дата не
меняются: меняется только `fact_opening_balance.is_confirmed` строк этой загрузки. Новая
загрузка остатка вставляет строки с `is_confirmed = false` (как и раньше), поэтому новое
значение снова требует подтверждения; прежнее подтверждение остаётся на своей загрузке.

История подтверждения (кто, когда, почему) — в существующем `audit_log`
(`OPENING_BALANCE_CONFIRMED`), отдельных колонок и миграций нет. Источник истины для Dashboard —
по-прежнему `is_confirmed` строк активной загрузки (D47): после подтверждения пометка
«остаток не подтверждён» исчезает со следующего запроса.

Подтверждение берёт ту же блокировку набора, что применение и откат загрузки остатка, поэтому
загрузка, применённая между чтением экрана и подтверждением, не будет подтверждена по ошибке:
запрос называет загрузку, и она обязана быть активной под блокировкой.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Final, Literal

from sqlalchemy import Engine, text

from app.services.auth.audit import write_audit
from app.services.auth.service import AuthPrincipal, utc_now
from app.services.calculations.context import snapshot_connection
from app.services.calculations.errors import YearNotAvailableError
from app.services.calculations.serialization import money
from app.services.imports.application import versioning

logger = logging.getLogger(__name__)

DATASET_OPENING_BALANCE: Final = "OPENING_BALANCE"
ACTION_CONFIRMED: Final = "OPENING_BALANCE_CONFIRMED"
AUDIT_ENTITY: Final = "import_batch"

ConfirmBlockReason = Literal["ALREADY_CONFIRMED"]


class OpeningBalanceNotFoundError(LookupError):
    """Загрузки начального остатка с таким номером нет."""

    def __init__(self, batch_id: int) -> None:
        super().__init__(f"загрузка начального остатка {batch_id} не найдена")
        self.batch_id = batch_id


class OpeningBalanceNotActiveError(RuntimeError):
    """Загрузка не является активным начальным остатком своего года."""

    def __init__(self, batch_id: int) -> None:
        super().__init__(f"загрузка {batch_id} не является активным начальным остатком")
        self.batch_id = batch_id


@dataclass(frozen=True, slots=True)
class OpeningBalanceItem:
    site_code: str | None
    site_name: str | None
    amount: Decimal


@dataclass(frozen=True, slots=True)
class Confirmation:
    """Последнее подтверждение этой загрузки по `audit_log`."""

    confirmed_at: datetime
    confirmed_by: str | None
    reason: str | None


@dataclass(frozen=True, slots=True)
class ActiveOpeningBalance:
    year: int
    balance_date: date
    amount: Decimal
    is_confirmed: bool
    source_ref: str | None
    batch_id: int
    version_no: int
    original_filename: str | None
    applied_at: datetime | None
    applied_by: str | None
    items: tuple[OpeningBalanceItem, ...]
    confirmation: Confirmation | None

    @property
    def confirm_block_reason(self) -> ConfirmBlockReason | None:
        return "ALREADY_CONFIRMED" if self.is_confirmed else None

    @property
    def can_confirm(self) -> bool:
        return self.confirm_block_reason is None


@dataclass(frozen=True, slots=True)
class OpeningBalanceOverview:
    year: int
    years: tuple[int, ...]
    balance: ActiveOpeningBalance | None


def january(year: int) -> int:
    """Начальный остаток года живёт в периоде января (как в контексте расчётов)."""
    return year * 100 + 1


# Годы календаря и признак «у года есть активный начальный остаток» — для года по умолчанию.
_YEARS_SQL: Final = text(
    "SELECT p.year, coalesce(bool_or(a.batch_id IS NOT NULL), false) AS has_balance "
    "FROM dim_period p "
    "LEFT JOIN dataset_version_active a "
    "  ON a.period_id = p.period_id AND a.dataset_type = :dataset "
    "GROUP BY p.year ORDER BY p.year"
)

# Строки активной загрузки остатка за январь года и последнее подтверждение этой загрузки.
_ACTIVE_SQL: Final = text(
    "SELECT b.batch_id, b.version_no, b.file_name, b.applied_at, "
    "       coalesce(applier.email, b.applied_by_email) AS applied_by, "
    "       o.balance_date, o.amount_rub, o.is_confirmed, o.source_ref, "
    "       s.code AS site_code, s.name AS site_name, "
    "       confirmed.occurred_at AS confirmed_at, confirmed.email AS confirmed_by, "
    "       confirmed.reason AS confirmed_reason "
    "FROM dataset_version_active a "
    "JOIN import_batch b ON b.batch_id = a.batch_id "
    "JOIN fact_opening_balance o ON o.import_batch_id = a.batch_id AND o.year = :year "
    "LEFT JOIN dim_site s ON s.site_id = o.site_id "
    "LEFT JOIN app_user applier ON applier.user_id = b.applied_by "
    "LEFT JOIN LATERAL ("
    "  SELECT l.occurred_at, coalesce(u.email, l.user_email) AS email, "
    "         l.payload ->> 'reason' AS reason "
    "  FROM audit_log l LEFT JOIN app_user u ON u.user_id = l.user_id "
    "  WHERE l.action = :action AND l.entity = :entity AND l.entity_id = a.batch_id::text "
    "  ORDER BY l.id DESC LIMIT 1"
    ") confirmed ON true "
    "WHERE a.dataset_type = :dataset AND a.period_id = :january "
    "ORDER BY s.sort_order NULLS FIRST, o.id"
)


def _default_year(years: Sequence[Any], today: datetime) -> int:
    """Последний год с активным начальным остатком; иначе текущий, иначе последний в календаре."""
    with_balance = [row.year for row in years if row.has_balance]
    if with_balance:
        return max(with_balance)
    calendar = [row.year for row in years]
    return today.year if today.year in calendar else max(calendar)


def _balance(year: int, rows: Sequence[Any]) -> ActiveOpeningBalance | None:
    if not rows:
        return None
    first = rows[0]
    confirmation = (
        None
        if first.confirmed_at is None
        else Confirmation(
            confirmed_at=first.confirmed_at,
            confirmed_by=first.confirmed_by,
            reason=first.confirmed_reason,
        )
    )
    return ActiveOpeningBalance(
        year=year,
        balance_date=first.balance_date,
        amount=sum((row.amount_rub for row in rows), Decimal(0)),
        # Как в расчётах (bool_and): остаток подтверждён, если подтверждены все его строки.
        is_confirmed=all(row.is_confirmed for row in rows),
        source_ref=next((row.source_ref for row in rows if row.source_ref), None),
        batch_id=first.batch_id,
        version_no=first.version_no,
        original_filename=first.file_name,
        applied_at=first.applied_at,
        applied_by=first.applied_by,
        items=tuple(
            OpeningBalanceItem(
                site_code=row.site_code, site_name=row.site_name, amount=row.amount_rub
            )
            for row in rows
        ),
        confirmation=confirmation,
    )


class OpeningBalanceAdminService:
    def __init__(self, engine: Engine, *, clock: Callable[[], datetime] = utc_now) -> None:
        self._engine = engine
        self._clock = clock

    def overview(self, year: int | None = None) -> OpeningBalanceOverview:
        """Активный начальный остаток года — два запроса в одном снимке.

        Raises:
            YearNotAvailableError: года нет в календаре.
        """
        with snapshot_connection(self._engine) as connection:
            years = connection.execute(_YEARS_SQL, {"dataset": DATASET_OPENING_BALANCE}).all()
            calendar = tuple(row.year for row in years)
            if year is None and calendar:
                year = _default_year(years, self._clock())
            if year is None or year not in calendar:
                raise YearNotAvailableError(year if year is not None else self._clock().year)
            rows = connection.execute(
                _ACTIVE_SQL,
                {
                    "dataset": DATASET_OPENING_BALANCE,
                    "january": january(year),
                    "year": year,
                    "action": ACTION_CONFIRMED,
                    "entity": AUDIT_ENTITY,
                },
            ).all()
        return OpeningBalanceOverview(year=year, years=calendar, balance=_balance(year, rows))

    def confirm(
        self, actor: AuthPrincipal, batch_id: int, *, reason: str
    ) -> tuple[bool, OpeningBalanceOverview]:
        """Подтверждает активный начальный остаток загрузки `batch_id`.

        Повторное подтверждение уже подтверждённого остатка ничего не пишет и возвращает
        `changed = False`.

        Raises:
            OpeningBalanceNotFoundError: загрузки остатка с таким номером нет.
            OpeningBalanceNotActiveError: загрузка не является активным остатком своего года.
        """
        with self._engine.begin() as connection:
            versioning.lock_dataset(connection, DATASET_OPENING_BALANCE, None)
            batch = connection.execute(
                text(
                    "SELECT year, version_no FROM import_batch "
                    "WHERE batch_id = :batch_id AND dataset_type = :dataset"
                ),
                {"batch_id": batch_id, "dataset": DATASET_OPENING_BALANCE},
            ).one_or_none()
            if batch is None:
                raise OpeningBalanceNotFoundError(batch_id)
            active = connection.execute(
                text(
                    "SELECT batch_id FROM dataset_version_active "
                    "WHERE dataset_type = :dataset AND period_id = :january"
                ),
                {"dataset": DATASET_OPENING_BALANCE, "january": january(batch.year)},
            ).scalar_one_or_none()
            if active != batch_id:
                raise OpeningBalanceNotActiveError(batch_id)
            confirmed = connection.execute(
                text(
                    "UPDATE fact_opening_balance SET is_confirmed = true "
                    "WHERE import_batch_id = :batch_id AND year = :year AND NOT is_confirmed "
                    "RETURNING id"
                ),
                {"batch_id": batch_id, "year": batch.year},
            ).all()
            changed = bool(confirmed)
            if changed:
                totals = connection.execute(
                    text(
                        "SELECT sum(amount_rub) AS amount, min(balance_date) AS balance_date, "
                        "       min(source_ref) AS source_ref "
                        "FROM fact_opening_balance "
                        "WHERE import_batch_id = :batch_id AND year = :year"
                    ),
                    {"batch_id": batch_id, "year": batch.year},
                ).one()
                write_audit(
                    connection,
                    occurred_at=self._clock(),
                    action=ACTION_CONFIRMED,
                    entity=AUDIT_ENTITY,
                    entity_id=batch_id,
                    user_id=actor.user_id,
                    payload={
                        "dataset_type": DATASET_OPENING_BALANCE,
                        "batch_id": batch_id,
                        "version_no": batch.version_no,
                        "year": batch.year,
                        "balance_date": totals.balance_date.isoformat(),
                        "amount_rub": money(totals.amount),
                        "source_ref": totals.source_ref,
                        "reason": reason,
                    },
                )
        # Причина — текст пользователя: она в аудите, а не в журнале приложения (D101).
        logger.info(
            "opening balance %s: batch=%s year=%s",
            "confirmed" if changed else "already confirmed",
            batch_id,
            batch.year,
        )
        return changed, self.overview(batch.year)
