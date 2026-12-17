"""Качество и происхождение данных, показанных на Dashboard.

Блок ничего не вычисляет о бизнесе: он отвечает на вопрос «откуда взяты эти цифры и
насколько они свежие». Всё берётся из уже прочитанного снимка контекста, поэтому новых
запросов к БД нет.

Состав:

* активная версия плана года;
* подтверждён ли начальный остаток (D14.b: флаг не прячется);
* когда в последний раз применялся импорт и какого набора;
* по каждому набору данных — сколько периодов активно и какие;
* статусы всех 12 месяцев по `FIN_FACT`: `CLOSED` / `OPEN` / `NO_DATA`.
"""

from datetime import datetime

from app.services.calculations.context import CalculationContext
from app.services.calculations.dto import DataQuality, DatasetState
from app.services.calculations.period_context import PeriodContext


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def data_quality_from_context(context: CalculationContext, period: PeriodContext) -> DataQuality:
    """Происхождение и актуальность данных снимка."""
    by_dataset: dict[str, list[tuple[int, datetime | None]]] = {}
    for version in context.active_versions:
        by_dataset.setdefault(version.dataset_type, []).append(
            (version.period_id, version.batch_applied_at)
        )

    datasets: list[DatasetState] = []
    latest_at: datetime | None = None
    latest_dataset: str | None = None
    for dataset_type, rows in sorted(by_dataset.items()):
        periods = sorted(period_id for period_id, _applied in rows)
        applied = [applied for _period, applied in rows if applied is not None]
        last_applied = max(applied) if applied else None
        if last_applied is not None and (latest_at is None or last_applied > latest_at):
            latest_at = last_applied
            latest_dataset = dataset_type
        datasets.append(
            DatasetState(
                dataset_type=dataset_type,
                active_periods=len(periods),
                first_period=periods[0] if periods else None,
                last_period=periods[-1] if periods else None,
                last_applied_at=_iso(last_applied),
            )
        )

    return DataQuality(
        plan_version_code=None if context.plan_version is None else context.plan_version.code,
        opening_balance_confirmed=context.opening_balance.is_confirmed,
        last_applied_at=_iso(latest_at),
        last_applied_dataset=latest_dataset,
        datasets=tuple(datasets),
        period_statuses=tuple((item, period.status_of(item)) for item in period.full_year_periods),
    )
