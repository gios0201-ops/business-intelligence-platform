"""keep the author readable after a user is deleted; mark deleted upload files

Revision ID: 0014
Revises: 0013
Create Date: 2026-09-29

Полное удаление пользователя (D148) убирает учётную запись из системы, но история
загрузок, периодов, версий плана и аудит обязаны остаться читаемыми. Ссылки на
`app_user` у всех исторических таблиц необязательные (`NO ACTION`, nullable), поэтому
физическое удаление строки требует обнулить их — а вместе со ссылкой пропал бы и автор.

Миграция добавляет снимок личности автора там, где приложение его показывает:

* `import_batch.uploaded_by_email` / `applied_by_email` — карточка и история загрузок;
* `period_data_status.changed_by_email` — кто менял статус периода;
* `plan_version.activated_by_email` — кто активировал версию плана;
* `audit_log.user_email` — автор события аудита, который обязан пережить удаление.

Колонки необязательные и по умолчанию пустые: пока пользователь существует, автор
читается по ссылке, а снимок заполняется только в момент удаления. Обратной засыпки нет —
она означала бы дублирование действующих данных.

Журналы `dataset_version_log` и `period_status_log` снимка не получают: приложение автора
из них не показывает, сами строки журнала остаются на месте.

Вторая часть миграции — отметка об удалённом файле загрузки (D149):
`import_batch.file_deleted_at`. Оригинал Excel удаляется из хранилища, а ключ
`stored_path` остаётся: рядом с ним лежит сводка загрузки, по которой карточка
по-прежнему читается. Отметка отличает «файл удалён» от «файла не было».

Downgrade убирает колонки. Исторические ссылки при этом не восстанавливаются: удалённый
пользователь после отката останется без имени, но ни одна строка истории не пропадёт.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMAIL_LENGTH = 320
SNAPSHOTS: tuple[tuple[str, str], ...] = (
    ("import_batch", "uploaded_by_email"),
    ("import_batch", "applied_by_email"),
    ("period_data_status", "changed_by_email"),
    ("plan_version", "activated_by_email"),
    ("audit_log", "user_email"),
)


def upgrade() -> None:
    for table, column in SNAPSHOTS:
        op.add_column(table, sa.Column(column, sa.String(EMAIL_LENGTH), nullable=True))
    op.add_column(
        "import_batch",
        sa.Column("file_deleted_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("import_batch", "file_deleted_at")
    for table, column in reversed(SNAPSHOTS):
        op.drop_column(table, column)
