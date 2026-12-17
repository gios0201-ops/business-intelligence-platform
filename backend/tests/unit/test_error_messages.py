"""У каждого кода ошибки есть текст.

Код без текста виден только в момент отказа: обработчик падает с KeyError и вместо
понятного ответа приходит 500 — ровно там, где приложение собиралось объяснить причину.
"""

from pathlib import Path
from typing import get_args

from app.api.v1.errors import MESSAGES
from app.api.v1.schemas.errors import ErrorCode


def test_every_error_code_has_a_message() -> None:
    assert set(get_args(ErrorCode)) == set(MESSAGES)


def test_messages_are_not_empty() -> None:
    assert all(message.strip() for message in MESSAGES.values())


def test_deprecated_actualized_at_is_not_read_or_written() -> None:
    """`period_data_status.actualized_at` объявлено DEPRECATED (D155) и не используется.

    Источник истины — таблица `period_actualization`. Колонка осталась физически, чтобы не
    терять исторические значения, но приложение к ней не обращается: единственное упоминание
    в коде — объявление в модели.
    """
    root = Path(__file__).resolve().parents[2] / "app"
    mentions = [
        f"{path.relative_to(root)}:{number}"
        for path in sorted(root.rglob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if "actualized_at" in line
    ]

    assert mentions == ["models/imports.py:226"], (
        "колонку читают или пишут помимо объявления модели: " + ", ".join(mentions)
    )
