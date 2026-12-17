"""Помощники тестов наблюдаемости: значения метрик и журнал в формате production.

Метрики процесса накапливаются между тестами, поэтому тесты сравнивают приращения, а не
абсолютные значения.
"""

import json
import logging
from collections.abc import Iterable
from typing import Any

from app.core import metrics
from app.core.logging import JsonFormatter


def sample(name: str, **labels: str) -> float:
    """Текущее значение серии; отсутствующая серия — 0."""
    return metrics.REGISTRY.get_sample_value(name, labels) or 0.0


def json_lines(records: Iterable[logging.LogRecord]) -> list[dict[str, Any]]:
    """Записи журнала так, как их увидит сборщик логов production."""
    formatter = JsonFormatter()
    return [json.loads(formatter.format(record)) for record in records]


def events(records: Iterable[logging.LogRecord], event: str) -> list[dict[str, Any]]:
    return [line for line in json_lines(records) if line["event"] == event]


# Журнал клиента тестов (httpx) — не журнал сервера.
CLIENT_LOGGERS = ("httpx", "httpcore")


class JsonLogCapture(logging.Handler):
    """Записи в формате production, отформатированные в момент вывода.

    Как и обработчик production, форматирует запись сразу: `request_id` берётся из контекста
    запроса, пока он жив. `caplog` форматирует позже, когда контекст уже сброшен.
    """

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.setFormatter(JsonFormatter())
        self.lines: list[dict[str, Any]] = []

    def emit(self, record: logging.LogRecord) -> None:
        if not record.name.startswith(CLIENT_LOGGERS):
            self.lines.append(json.loads(self.format(record)))

    def events(self, event: str) -> list[dict[str, Any]]:
        return [line for line in self.lines if line["event"] == event]

    @property
    def text(self) -> str:
        return "\n".join(json.dumps(line, ensure_ascii=False) for line in self.lines)
