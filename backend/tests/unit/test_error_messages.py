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
        (path.relative_to(root).as_posix(), line.strip())
        for path in sorted(root.rglob("*.py"))
        for line in path.read_text(encoding="utf-8").splitlines()
        if "actualized_at" in line
    ]

    assert mentions == [
        ("models/imports.py", "actualized_at: Mapped[date | None] = mapped_column(Date)")
    ], "Единственное допустимое упоминание поля — его объявление в модели"
