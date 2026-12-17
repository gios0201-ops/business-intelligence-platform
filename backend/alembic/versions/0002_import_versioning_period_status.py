"""import batches, dataset versions and period status

Revision ID: 0002
Revises: 0001
Create Date: 2026-09-11

Загрузки со scope периодов, активные версии данных, журнал версий и статусы периодов
(ADR-002). Внешние ключи на app_user добавляет миграция 0006.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "import_batch",
        sa.Column("batch_id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("dataset_type", sa.String(length=32), nullable=False),
        sa.Column(
            "status", sa.String(length=32), server_default=sa.text("'UPLOADED'"), nullable=False
        ),
        sa.Column(
            "source_system", sa.String(length=16), server_default=sa.text("'EXCEL'"), nullable=False
        ),
        sa.Column("year", sa.SmallInteger(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("period_from", sa.Integer(), nullable=False),
        sa.Column("period_to", sa.Integer(), nullable=False),
        sa.Column("plan_version_id", sa.BigInteger(), nullable=True),
        sa.Column("file_name", sa.String(length=255), nullable=True),
        sa.Column("file_size", sa.BigInteger(), nullable=True),
        sa.Column("file_sha256", sa.String(length=64), nullable=True),
        # Ссылка на файл во внешнем хранилище: содержимое файлов в БД не хранится.
        sa.Column("stored_path", sa.Text(), nullable=True),
        sa.Column("template_version", sa.String(length=32), nullable=True),
        sa.Column("unit", sa.String(length=16), nullable=True),
        sa.Column("rows_total", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("rows_ignored_empty", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("rows_valid", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("rows_rejected", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("uploaded_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_by", sa.BigInteger(), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "(dataset_type = 'FIN_PLAN') = (plan_version_id IS NOT NULL)",
            name=op.f("ck_import_batch_plan_version_required"),
        ),
        sa.CheckConstraint(
            "dataset_type IN ('FIN_FACT', 'FIN_PLAN', 'HEADCOUNT_PLAN', 'HEADCOUNT_FACT', 'OPENING_BALANCE', 'LIMITS_INPUT', 'LIMITS_ACTUAL_SNAPSHOT')",
            name=op.f("ck_import_batch_dataset_type"),
        ),
        sa.CheckConstraint(
            "file_sha256 IS NULL OR file_sha256 ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_import_batch_file_sha256_format"),
        ),
        sa.CheckConstraint(
            "source_system <> 'EXCEL' OR (file_name IS NOT NULL AND file_sha256 IS NOT NULL)",
            name=op.f("ck_import_batch_excel_file_required"),
        ),
        sa.CheckConstraint(
            "source_system IN ('EXCEL', 'CF_RF', '1C_BUH', '1C_ZUP')",
            name=op.f("ck_import_batch_source_system"),
        ),
        sa.CheckConstraint(
            "status IN ('UPLOADED', 'VALIDATING', 'VALIDATION_FAILED', 'VALIDATED', 'APPLIED', 'SUPERSEDED', 'ROLLED_BACK', 'CANCELLED')",
            name=op.f("ck_import_batch_status"),
        ),
        sa.CheckConstraint("unit IN ('RUB', 'MLN_RUB')", name=op.f("ck_import_batch_unit")),
        sa.CheckConstraint(
            "file_size IS NULL OR file_size >= 0",
            name=op.f("ck_import_batch_file_size_non_negative"),
        ),
        sa.CheckConstraint(
            "period_from <= period_to", name=op.f("ck_import_batch_period_scope_order")
        ),
        sa.CheckConstraint(
            "rows_total >= 0 AND rows_ignored_empty >= 0 AND rows_valid >= 0 AND rows_rejected >= 0",
            name=op.f("ck_import_batch_row_counters_non_negative"),
        ),
        sa.CheckConstraint("version_no > 0", name=op.f("ck_import_batch_version_no_positive")),
        sa.CheckConstraint(
            "year = period_from / 100", name=op.f("ck_import_batch_year_matches_scope")
        ),
        sa.ForeignKeyConstraint(
            ["period_from"], ["dim_period.period_id"], name=op.f("fk_import_batch_period_from")
        ),
        sa.ForeignKeyConstraint(
            ["period_to"], ["dim_period.period_id"], name=op.f("fk_import_batch_period_to")
        ),
        sa.ForeignKeyConstraint(
            ["plan_version_id"],
            ["plan_version.plan_version_id"],
            name=op.f("fk_import_batch_plan_version_id"),
        ),
        sa.PrimaryKeyConstraint("batch_id", name=op.f("pk_import_batch")),
        sa.UniqueConstraint("batch_id", "dataset_type", name="uq_import_batch_id_dataset"),
        sa.UniqueConstraint(
            "dataset_type", "year", "version_no", name="uq_import_batch_dataset_year_version"
        ),
    )
    op.create_table(
        "import_error",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("batch_id", sa.BigInteger(), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("sheet", sa.String(length=100), nullable=True),
        sa.Column("row_no", sa.Integer(), nullable=True),
        sa.Column("column_name", sa.String(length=100), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("raw_value", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "severity IN ('ERROR', 'WARNING', 'INFO')", name=op.f("ck_import_error_severity")
        ),
        sa.CheckConstraint(
            "row_no IS NULL OR row_no > 0", name=op.f("ck_import_error_row_no_positive")
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"], ["import_batch.batch_id"], name=op.f("fk_import_error_batch_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_error")),
    )
    op.create_index(op.f("ix_import_error_batch_id"), "import_error", ["batch_id"], unique=False)
    op.create_table(
        "dataset_version_active",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("dataset_type", sa.String(length=32), nullable=False),
        sa.Column("plan_version_id", sa.BigInteger(), nullable=True),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "activated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("activated_by", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "(dataset_type = 'FIN_PLAN') = (plan_version_id IS NOT NULL)",
            name=op.f("ck_dataset_version_active_plan_version_required"),
        ),
        sa.CheckConstraint(
            "dataset_type IN ('FIN_FACT', 'FIN_PLAN', 'HEADCOUNT_PLAN', 'HEADCOUNT_FACT', 'OPENING_BALANCE', 'LIMITS_INPUT', 'LIMITS_ACTUAL_SNAPSHOT')",
            name=op.f("ck_dataset_version_active_dataset_type"),
        ),
        # Активная версия ссылается на батч того же набора данных.
        sa.ForeignKeyConstraint(
            ["batch_id", "dataset_type"],
            ["import_batch.batch_id", "import_batch.dataset_type"],
            name="fk_dataset_version_active_batch",
        ),
        sa.ForeignKeyConstraint(
            ["period_id"],
            ["dim_period.period_id"],
            name=op.f("fk_dataset_version_active_period_id"),
        ),
        sa.ForeignKeyConstraint(
            ["plan_version_id"],
            ["plan_version.plan_version_id"],
            name=op.f("fk_dataset_version_active_plan_version_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dataset_version_active")),
        # NULLS NOT DISTINCT: для наборов без версии плана NULL считается одним значением.
        sa.UniqueConstraint(
            "dataset_type",
            "plan_version_id",
            "period_id",
            name="uq_dataset_version_active_scope",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "dataset_version_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("dataset_type", sa.String(length=32), nullable=False),
        sa.Column("plan_version_id", sa.BigInteger(), nullable=True),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.BigInteger(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.String(length=16), nullable=False),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("changed_by", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "action IN ('ACTIVATE', 'DEACTIVATE')", name=op.f("ck_dataset_version_log_action")
        ),
        sa.CheckConstraint(
            "dataset_type IN ('FIN_FACT', 'FIN_PLAN', 'HEADCOUNT_PLAN', 'HEADCOUNT_FACT', 'OPENING_BALANCE', 'LIMITS_INPUT', 'LIMITS_ACTUAL_SNAPSHOT')",
            name=op.f("ck_dataset_version_log_dataset_type"),
        ),
        sa.CheckConstraint(
            "reason IN ('APPLY', 'ROLLBACK', 'RESTORE')", name=op.f("ck_dataset_version_log_reason")
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"], ["import_batch.batch_id"], name=op.f("fk_dataset_version_log_batch_id")
        ),
        sa.ForeignKeyConstraint(
            ["period_id"], ["dim_period.period_id"], name=op.f("fk_dataset_version_log_period_id")
        ),
        sa.ForeignKeyConstraint(
            ["plan_version_id"],
            ["plan_version.plan_version_id"],
            name=op.f("fk_dataset_version_log_plan_version_id"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dataset_version_log")),
    )
    op.create_index(
        "ix_dataset_version_log_scope",
        "dataset_version_log",
        ["dataset_type", "period_id", "changed_at"],
        unique=False,
    )
    op.create_table(
        "period_data_status",
        sa.Column("dataset_type", sa.String(length=32), nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("changed_by", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "dataset_type IN ('FIN_FACT', 'HEADCOUNT_FACT')",
            name=op.f("ck_period_data_status_dataset_type"),
        ),
        sa.CheckConstraint(
            "status IN ('NO_DATA', 'OPEN', 'CLOSED')", name=op.f("ck_period_data_status_status")
        ),
        sa.ForeignKeyConstraint(
            ["period_id"], ["dim_period.period_id"], name=op.f("fk_period_data_status_period_id")
        ),
        sa.PrimaryKeyConstraint("dataset_type", "period_id", name=op.f("pk_period_data_status")),
    )
    op.create_table(
        "period_status_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("dataset_type", sa.String(length=32), nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("from_status", sa.String(length=16), nullable=True),
        sa.Column("to_status", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("batch_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("changed_by", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "dataset_type IN ('FIN_FACT', 'HEADCOUNT_FACT')",
            name=op.f("ck_period_status_log_dataset_type"),
        ),
        sa.CheckConstraint(
            "from_status IN ('NO_DATA', 'OPEN', 'CLOSED')",
            name=op.f("ck_period_status_log_from_status"),
        ),
        sa.CheckConstraint(
            "to_status IN ('NO_DATA', 'OPEN', 'CLOSED')",
            name=op.f("ck_period_status_log_to_status"),
        ),
        sa.CheckConstraint(
            "from_status IS DISTINCT FROM to_status",
            name=op.f("ck_period_status_log_status_changed"),
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"], ["import_batch.batch_id"], name=op.f("fk_period_status_log_batch_id")
        ),
        sa.ForeignKeyConstraint(
            ["period_id"], ["dim_period.period_id"], name=op.f("fk_period_status_log_period_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_period_status_log")),
    )
    op.create_index(
        "ix_period_status_log_scope",
        "period_status_log",
        ["dataset_type", "period_id", "changed_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_period_status_log_scope", table_name="period_status_log")
    op.drop_table("period_status_log")
    op.drop_table("period_data_status")
    op.drop_index("ix_dataset_version_log_scope", table_name="dataset_version_log")
    op.drop_table("dataset_version_log")
    op.drop_table("dataset_version_active")
    op.drop_index(op.f("ix_import_error_batch_id"), table_name="import_error")
    op.drop_table("import_error")
    op.drop_table("import_batch")
