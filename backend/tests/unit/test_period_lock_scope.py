"""Смена статуса периода и запись данных делят один ключ блокировки.

Закрытие периода берёт ключ `(набор, 0)`, а применение и откат — `(набор, версия плана)`.
Ключи совпадают, только пока наборы со статусами периодов версионируются без версии плана.
Если это когда-нибудь изменится, сериализация молча перестанет работать — этот тест упадёт
раньше.
"""

from app.models.imports import PERIOD_STATUS_DATASETS
from app.services.imports.admin.service import PLAN_VERSION_DATASETS


def test_period_status_datasets_are_not_plan_versioned() -> None:
    assert set(PERIOD_STATUS_DATASETS).isdisjoint(PLAN_VERSION_DATASETS)
