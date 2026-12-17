"""period actualization date belongs to the month, not to a dataset

Revision ID: 0016
Revises: 0015
Create Date: 2026-09-29

Дата актуализации перестаёт быть свойством пары «набор данных — месяц» и становится
свойством самого месяца (D155). Прежняя модель (D153) была верна технически — деньги и
численность грузятся отдельно, — но пользователю она обещала больше, чем он спрашивает:
он хочет знать, на какую дату актуален февраль, а не февраль по деньгам и февраль по
численности по отдельности. Из-за этого месяц с датой у одного набора показывался как
«актуализирован не полностью», хотя человек уже сказал, на какую дату данные верны.

Новая таблица `period_actualization`: строка на месяц. Строка есть — дата известна; строки
нет — месяц не актуализировали. Нулевого значения в колонке намеренно нет: иначе «даты нет»
имело бы два представления, и их пришлось бы различать в каждом запросе.

Перенос существующих дат — самое старое из известных значений месяца
(`MIN(period_data_status.actualized_at)`): период целиком актуален только до самой старой из
дат своих наборов, и это та же осторожная семантика, по которой считался агрегат. Месяцы, у
которых дат не было, строки не получают.

Прежняя колонка `period_data_status.actualized_at` остаётся физически, но источником правды
быть перестаёт: новый код её не читает и не пишет. Удаление — отдельной миграцией позже,
когда станет ясно, что возвращаться не придётся.

Downgrade убирает только новую таблицу. Прежняя колонка не трогается, поэтому данные,
перенесённые наверх, после отката остаются доступны там, где лежали.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "period_actualization",
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("actualization_date", sa.Date(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(
            ["period_id"], ["dim_period.period_id"], name=op.f("fk_period_actualization_period_id")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["app_user.user_id"], name=op.f("fk_period_actualization_updated_by")
        ),
        sa.PrimaryKeyConstraint("period_id", name=op.f("pk_period_actualization")),
    )
    # Самая старая из дат наборов месяца: период целиком актуален только до неё.
    op.execute(
        """
        INSERT INTO period_actualization (period_id, actualization_date, updated_by)
        SELECT period_id, min(actualized_at), NULL
        FROM period_data_status
        WHERE actualized_at IS NOT NULL
        GROUP BY period_id
        """
    )


def downgrade() -> None:
    op.drop_table("period_actualization")
