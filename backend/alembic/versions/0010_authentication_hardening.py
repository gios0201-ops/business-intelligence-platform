"""authentication hardening: explicit OTP invalidation

Revision ID: 0010
Revises: 0009
Create Date: 2026-09-14

Схема 0006 уже хранит пользователей, роли, коды и сессии в виде хэшей. Для входа по OTP
не хватает одного состояния: код аннулирован — вытеснен более новым кодом или исчерпал
попытки. Отмечать его через `consumed_at` неверно (код не использован), затирать
`expires_at` — терять факт выпуска, а удалять строку нельзя: по истории выпуска считаются
пауза и часовой лимит запросов (D61).

У кода не больше одного конечного состояния: использован или аннулирован.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "auth_otp",
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_auth_otp_single_terminal_state"),
        "auth_otp",
        "consumed_at IS NULL OR invalidated_at IS NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_auth_otp_single_terminal_state"), "auth_otp", type_="check")
    op.drop_column("auth_otp", "invalidated_at")
