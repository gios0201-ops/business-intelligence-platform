"""users, roles, auth storage, audit and settings

Revision ID: 0006
Revises: 0005
Create Date: 2026-09-11

Только хранение: пользователи, роли, одноразовые коды и сессии (всегда в виде хэшей),
аудит и настройки. В конце добавляются внешние ключи на app_user из ранее созданных таблиц.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Колонки-ссылки на app_user, созданные в миграциях 0001–0005.
DEFERRED_USER_FOREIGN_KEYS = (
    ("plan_version", "created_by"),
    ("plan_version", "activated_by"),
    ("import_batch", "uploaded_by"),
    ("import_batch", "applied_by"),
    ("dataset_version_active", "activated_by"),
    ("dataset_version_log", "changed_by"),
    ("period_data_status", "changed_by"),
    ("period_status_log", "changed_by"),
    ("map_source_article", "confirmed_by"),
    ("map_limit_article_category", "confirmed_by"),
)


def upgrade() -> None:
    op.create_table(
        "app_user",
        sa.Column("user_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        # Email хранится в нижнем регистре: уникальность без учёта регистра обычным UNIQUE.
        sa.CheckConstraint(
            "email = lower(email) AND position('@' in email) > 1",
            name=op.f("ck_app_user_email_normalized"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["app_user.user_id"], name=op.f("fk_app_user_created_by")
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_app_user")),
        sa.UniqueConstraint("email", name=op.f("uq_app_user_email")),
    )
    op.create_table(
        "role",
        sa.Column("role_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.CheckConstraint("code ~ '^[A-Z][A-Z0-9_]*$'", name=op.f("ck_role_code_format")),
        sa.PrimaryKeyConstraint("role_id", name=op.f("pk_role")),
        sa.UniqueConstraint("code", name=op.f("uq_role_code")),
    )
    op.create_table(
        "user_role",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("role_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["role_id"], ["role.role_id"], name=op.f("fk_user_role_role_id")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.user_id"], name=op.f("fk_user_role_user_id")
        ),
        sa.PrimaryKeyConstraint("user_id", "role_id", name=op.f("pk_user_role")),
    )
    op.create_table(
        "auth_otp",
        sa.Column("otp_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        # Хранится только хэш кода.
        sa.Column("code_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("request_ip", postgresql.INET(), nullable=True),
        sa.CheckConstraint(
            "email = lower(email) AND position('@' in email) > 1",
            name=op.f("ck_auth_otp_email_normalized"),
        ),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_auth_otp_attempts_non_negative")),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_auth_otp_expires_after_created")
        ),
        sa.PrimaryKeyConstraint("otp_id", name=op.f("pk_auth_otp")),
    )
    op.create_index("ix_auth_otp_email_created", "auth_otp", ["email", "created_at"], unique=False)
    op.create_table(
        "user_session",
        sa.Column("session_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        # Хранится только хэш токена сессии.
        sa.Column("token_hash", sa.String(length=255), nullable=False),
        sa.Column("auth_method", sa.String(length=16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("ip", postgresql.INET(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "auth_method IN ('OTP', 'DEV_LOGIN')", name=op.f("ck_user_session_auth_method")
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_user_session_expires_after_created")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.user_id"], name=op.f("fk_user_session_user_id")
        ),
        sa.PrimaryKeyConstraint("session_id", name=op.f("pk_user_session")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_user_session_token_hash")),
    )
    op.create_index(op.f("ix_user_session_user_id"), "user_session", ["user_id"], unique=False)
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("entity", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.user_id"], name=op.f("fk_audit_log_user_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_log")),
    )
    op.create_index("ix_audit_log_entity", "audit_log", ["entity", "entity_id"], unique=False)
    op.create_index("ix_audit_log_occurred_at", "audit_log", ["occurred_at"], unique=False)
    op.create_table(
        "app_setting",
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["app_user.user_id"], name=op.f("fk_app_setting_updated_by")
        ),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_app_setting")),
    )

    for table, column in DEFERRED_USER_FOREIGN_KEYS:
        op.create_foreign_key(
            op.f(f"fk_{table}_{column}"), table, "app_user", [column], ["user_id"]
        )


def downgrade() -> None:
    for table, column in DEFERRED_USER_FOREIGN_KEYS:
        op.drop_constraint(op.f(f"fk_{table}_{column}"), table, type_="foreignkey")

    op.drop_table("app_setting")
    op.drop_index("ix_audit_log_occurred_at", table_name="audit_log")
    op.drop_index("ix_audit_log_entity", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_index(op.f("ix_user_session_user_id"), table_name="user_session")
    op.drop_table("user_session")
    op.drop_index("ix_auth_otp_email_created", table_name="auth_otp")
    op.drop_table("auth_otp")
    op.drop_table("user_role")
    op.drop_table("role")
    op.drop_table("app_user")
