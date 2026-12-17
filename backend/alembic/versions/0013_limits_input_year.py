"""limits input without as-of date: explicit upload year

Revision ID: 0013
Revises: 0011
Create Date: 2026-09-28

Фаза 2.5E, D145: год загрузки лимитов задаёт пользователь, а не «Дата актуальности» файла.
У шаблона `LIMITS_INPUT` версии 3 колонки «Дата актуальности» нет, поэтому у новых строк
`fact_limit_input.as_of_date` значения не будет.

Миграция делает колонку необязательной. Существующие строки не меняются: у загрузок прежних
версий дата остаётся ровно такой, какой была. Ничего не удаляется и не переписывается.

Номер 0013 выбран намеренно: 0012 зарезервирована за AD FS (фаза 2.4), чья ветка ещё не
влита. Общий предок обеих — 0011.

Downgrade восстанавливает NOT NULL. Чтобы не потерять строки, у которых даты нет, он
проставляет им 1 января года их загрузки (`import_batch.year`) — значение, выводимое из
самих данных, а не придуманное. Если год батча неизвестен, миграция останавливается с
объяснением, а не портит данные.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("fact_limit_input", "as_of_date", existing_type=sa.Date(), nullable=True)


def downgrade() -> None:
    connection = op.get_bind()
    orphans = connection.execute(
        sa.text(
            "SELECT count(*) FROM fact_limit_input f "
            "JOIN import_batch b ON b.batch_id = f.import_batch_id "
            "WHERE f.as_of_date IS NULL AND b.year IS NULL"
        )
    ).scalar_one()
    if orphans:
        raise RuntimeError(
            f"{orphans} строк fact_limit_input без даты актуальности и без года загрузки: "
            "восстановить NOT NULL без потери смысла нельзя"
        )
    connection.execute(
        sa.text(
            "UPDATE fact_limit_input f SET as_of_date = make_date(b.year, 1, 1) "
            "FROM import_batch b "
            "WHERE b.batch_id = f.import_batch_id AND f.as_of_date IS NULL"
        )
    )
    op.alter_column("fact_limit_input", "as_of_date", existing_type=sa.Date(), nullable=False)
