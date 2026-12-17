"""period actualization date: when the data of a month was last refreshed on purpose

Revision ID: 0015
Revises: 0014
Create Date: 2026-09-29

Дата актуализации перестаёт быть одной на всю систему и становится свойством периода
(D153). Раньше администратор ставил одну глобальную отметку в `app_setting`; она не
могла быть правдой одновременно для января и для февраля, которые обновляются в разные
дни.

Хранилище — существующая таблица состояния периода `period_data_status`, ключ которой
уже `(dataset_type, period_id)`. Она ведётся ровно для наборов факта (`FIN_FACT`,
`HEADCOUNT_FACT`) — то есть для тех данных, которые и актуализируются ежемесячно, — и
уже отвечает за OPEN/CLOSED того же периода. Отдельная таблица повторила бы этот ключ и
этот жизненный цикл, ничего не добавив.

Колонка необязательная и пустая: обратной засыпки нет. Глобальная отметка, если она была
установлена, по месяцам не разносится — у неё нет бизнес-основания считаться датой
каждого месяца (D153). Пока даты нет, приложение ничего не обещает пользователю.

Downgrade убирает колонку; статусы периодов и история не затрагиваются.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("period_data_status", sa.Column("actualized_at", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("period_data_status", "actualized_at")
