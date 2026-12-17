"""Период(ы), которые покрывает загрузка.

Scope определяется по нормализованным строкам, а не по имени файла. Активной версией
батч становится только в тех периодах, которые он действительно покрывает: файл за
январь и март не трогает февраль.

Наборы с месячной детализацией берут период из строки. Наборы, у которых период в данных
отсутствует, приводятся к январю соответствующего года:

* `OPENING_BALANCE` — остаток на начало года (D14);
* `LIMITS_ACTUAL_SNAPSHOT` — снимок факта за год из колонки «Год»;
* `LIMITS_INPUT` — входные значения года: у шаблона v3 год выбирает пользователь при
  загрузке, у прежнего v2 он взят из «Даты актуальности» (D145). Более свежий файл того же
  года заменяет предыдущий. Лимиты ГГЭ (второй лист шаблона) года не несут и входят в тот
  же батч.
"""

from collections.abc import Sequence
from typing import Final

from app.services.imports.templates.records import ImportRecord, LimitInputRecord

MONTHLY_DATASETS: Final = frozenset({"FIN_FACT", "FIN_PLAN", "HEADCOUNT_PLAN", "HEADCOUNT_FACT"})
YEAR_DATASETS: Final = frozenset({"OPENING_BALANCE", "LIMITS_ACTUAL_SNAPSHOT"})
AS_OF_DATASETS: Final = frozenset({"LIMITS_INPUT"})

JANUARY: Final = 1


class ScopeUndeterminedError(ValueError):
    """Из строк файла не удалось получить ни одного периода."""


def _january(year: int) -> int:
    return year * 100 + JANUARY


def covers_months(dataset_type: str) -> bool:
    """Набор описывает месяцы, а не год целиком.

    Только такие наборы обновляют данные конкретного месяца, поэтому только они датируют его
    актуализацию (D156): годовой остаток или лимиты года месяц не обновляют.
    """
    return dataset_type in MONTHLY_DATASETS


def covered_periods(dataset_type: str, records: Sequence[ImportRecord]) -> tuple[int, ...]:
    """Периоды, в которых батч станет активной версией, по возрастанию."""
    if dataset_type in MONTHLY_DATASETS:
        periods = {record.period_id for record in records}
    elif dataset_type in YEAR_DATASETS:
        periods = {_january(record.year) for record in records}
    elif dataset_type in AS_OF_DATASETS:
        periods = {
            _january(record.year) for record in records if isinstance(record, LimitInputRecord)
        }
    else:
        raise ValueError(f"неизвестный набор данных: {dataset_type}")
    if not periods:
        raise ScopeUndeterminedError(dataset_type)
    return tuple(sorted(periods))


def scope_bounds(periods: Sequence[int]) -> tuple[int, int]:
    """Границы scope для `import_batch.period_from` / `period_to`."""
    if not periods:
        raise ScopeUndeterminedError("пустой список периодов")
    return min(periods), max(periods)
