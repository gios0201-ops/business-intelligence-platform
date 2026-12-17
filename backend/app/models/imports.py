# Modified for the Nova BI demo edition. See NOTICE.
"""Загрузки, версии данных по периодам и статусы периодов (ADR-002)."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, values_check

DATASET_TYPES = (
    "FIN_FACT",
    "FIN_PLAN",
    "HEADCOUNT_PLAN",
    "HEADCOUNT_FACT",
    "OPENING_BALANCE",
    "LIMITS_INPUT",
    "LIMITS_ACTUAL_SNAPSHOT",
)
BATCH_STATUSES = (
    "UPLOADED",
    "VALIDATING",
    "VALIDATION_FAILED",
    "VALIDATED",
    "APPLIED",
    "SUPERSEDED",
    "ROLLED_BACK",
    "CANCELLED",
)
# LEGACY_NOVA добавлен миграцией 0009 (D32): исторические данные не маскируются под EXCEL.
BATCH_SOURCE_SYSTEMS = ("EXCEL", "CF_RF", "1C_BUH", "1C_ZUP", "LEGACY_NOVA")
# COUNT добавлен миграцией 0008 (D27): наборы численности измеряются в людях.
AMOUNT_UNITS = ("RUB", "MLN_RUB", "COUNT")
ERROR_SEVERITIES = ("ERROR", "WARNING", "INFO")
VERSION_ACTIONS = ("ACTIVATE", "DEACTIVATE")
VERSION_REASONS = ("APPLY", "ROLLBACK", "RESTORE")
PERIOD_STATUS_DATASETS = ("FIN_FACT", "HEADCOUNT_FACT")
PERIOD_STATUSES = ("NO_DATA", "OPEN", "CLOSED")


class ImportBatch(Base):
    """Загрузка набора данных со scope периодов. Файл хранится вне БД (D21)."""

    __tablename__ = "import_batch"
    __table_args__ = (
        UniqueConstraint(
            "dataset_type", "year", "version_no", name="uq_import_batch_dataset_year_version"
        ),
        # Цель составного FK из dataset_version_active: активная версия
        # ссылается на батч того же набора данных.
        UniqueConstraint("batch_id", "dataset_type", name="uq_import_batch_id_dataset"),
        values_check("dataset_type", DATASET_TYPES, "dataset_type"),
        values_check("status", BATCH_STATUSES, "status"),
        values_check("source_system", BATCH_SOURCE_SYSTEMS, "source_system"),
        values_check("unit", AMOUNT_UNITS, "unit"),
        CheckConstraint("period_from <= period_to", name="period_scope_order"),
        CheckConstraint("year = period_from / 100", name="year_matches_scope"),
        CheckConstraint(
            "(dataset_type = 'FIN_PLAN') = (plan_version_id IS NOT NULL)",
            name="plan_version_required",
        ),
        CheckConstraint(
            "file_sha256 IS NULL OR file_sha256 ~ '^[0-9a-f]{64}$'", name="file_sha256_format"
        ),
        CheckConstraint(
            "source_system <> 'EXCEL' OR (file_name IS NOT NULL AND file_sha256 IS NOT NULL)",
            name="excel_file_required",
        ),
        CheckConstraint("version_no > 0", name="version_no_positive"),
        CheckConstraint("file_size IS NULL OR file_size >= 0", name="file_size_non_negative"),
        CheckConstraint(
            "rows_total >= 0 AND rows_ignored_empty >= 0 "
            "AND rows_valid >= 0 AND rows_rejected >= 0",
            name="row_counters_non_negative",
        ),
    )

    batch_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    dataset_type: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), server_default=text("'UPLOADED'"))
    source_system: Mapped[str] = mapped_column(String(16), server_default=text("'EXCEL'"))
    year: Mapped[int] = mapped_column(SmallInteger)
    version_no: Mapped[int] = mapped_column(Integer)
    period_from: Mapped[int] = mapped_column(ForeignKey("dim_period.period_id"))
    period_to: Mapped[int] = mapped_column(ForeignKey("dim_period.period_id"))
    plan_version_id: Mapped[int | None] = mapped_column(ForeignKey("plan_version.plan_version_id"))
    file_name: Mapped[str | None] = mapped_column(String(255))
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    file_sha256: Mapped[str | None] = mapped_column(String(64))
    # Ссылка на файл во внешнем хранилище (вне Git и вне БД), без содержимого файла.
    stored_path: Mapped[str | None] = mapped_column(Text)
    template_version: Mapped[str | None] = mapped_column(String(32))
    unit: Mapped[str | None] = mapped_column(String(16))
    rows_total: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    rows_ignored_empty: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    rows_valid: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    rows_rejected: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    #: Снимок автора на момент его удаления: ссылка обнуляется, история остаётся читаемой (D148).
    uploaded_by_email: Mapped[str | None] = mapped_column(String(320))
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    applied_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    #: Снимок автора на момент его удаления: ссылка обнуляется, история остаётся читаемой (D148).
    applied_by_email: Mapped[str | None] = mapped_column(String(320))
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Когда оригинал файла удалён из хранилища; ключ остаётся ради сводки загрузки (D149).
    file_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comment: Mapped[str | None] = mapped_column(Text)


class ImportBatchError(Base):
    """Ошибка или предупреждение валидации строки загрузки."""

    __tablename__ = "import_error"
    __table_args__ = (
        values_check("severity", ERROR_SEVERITIES, "severity"),
        CheckConstraint("row_no IS NULL OR row_no > 0", name="row_no_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("import_batch.batch_id"), index=True)
    severity: Mapped[str] = mapped_column(String(16))
    sheet: Mapped[str | None] = mapped_column(String(100))
    row_no: Mapped[int | None] = mapped_column(Integer)
    column_name: Mapped[str | None] = mapped_column(String(100))
    error_code: Mapped[str] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(Text)
    raw_value: Mapped[str | None] = mapped_column(Text)


class DatasetVersionActive(Base):
    """Активный батч набора данных в периоде (одна запись на набор, версию плана и период)."""

    __tablename__ = "dataset_version_active"
    __table_args__ = (
        UniqueConstraint(
            "dataset_type",
            "plan_version_id",
            "period_id",
            name="uq_dataset_version_active_scope",
            postgresql_nulls_not_distinct=True,
        ),
        ForeignKeyConstraint(
            ["batch_id", "dataset_type"],
            ["import_batch.batch_id", "import_batch.dataset_type"],
            name="fk_dataset_version_active_batch",
        ),
        values_check("dataset_type", DATASET_TYPES, "dataset_type"),
        CheckConstraint(
            "(dataset_type = 'FIN_PLAN') = (plan_version_id IS NOT NULL)",
            name="plan_version_required",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    dataset_type: Mapped[str] = mapped_column(String(32))
    plan_version_id: Mapped[int | None] = mapped_column(ForeignKey("plan_version.plan_version_id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("dim_period.period_id"))
    batch_id: Mapped[int] = mapped_column(BigInteger)
    activated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    activated_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))


class DatasetVersionLog(Base):
    """История активаций и откатов версий данных по периодам."""

    __tablename__ = "dataset_version_log"
    __table_args__ = (
        values_check("dataset_type", DATASET_TYPES, "dataset_type"),
        values_check("action", VERSION_ACTIONS, "action"),
        values_check("reason", VERSION_REASONS, "reason"),
        Index("ix_dataset_version_log_scope", "dataset_type", "period_id", "changed_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    dataset_type: Mapped[str] = mapped_column(String(32))
    plan_version_id: Mapped[int | None] = mapped_column(ForeignKey("plan_version.plan_version_id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("dim_period.period_id"))
    batch_id: Mapped[int] = mapped_column(ForeignKey("import_batch.batch_id"))
    action: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(16))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))


class PeriodDataStatus(Base):
    """Статус периода набора (AR-6). Не выводится из наличия строк; отсутствие строки = NO_DATA."""

    __tablename__ = "period_data_status"
    __table_args__ = (
        values_check("dataset_type", PERIOD_STATUS_DATASETS, "dataset_type"),
        values_check("status", PERIOD_STATUSES, "status"),
    )

    dataset_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("dim_period.period_id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    #: Снимок автора на момент его удаления: ссылка обнуляется, история остаётся читаемой (D148).
    changed_by_email: Mapped[str | None] = mapped_column(String(320))
    #: DEPRECATED (D155, миграция 0016): дата актуализации переехала в `period_actualization`
    #: и принадлежит месяцу, а не паре «набор — месяц». Колонка оставлена на один релиз;
    #: код её не читает и не пишет.
    actualized_at: Mapped[date | None] = mapped_column(Date)


class PeriodActualization(Base):
    """Дата, на которую данные месяца считаются актуальными (D155).

    Строка на месяц: она есть — дата известна, её нет — месяц не актуализировали. Дату
    ставит человек; ни загрузка, ни активация версии, ни выкат её не двигают.
    """

    __tablename__ = "period_actualization"

    period_id: Mapped[int] = mapped_column(ForeignKey("dim_period.period_id"), primary_key=True)
    actualization_date: Mapped[date] = mapped_column(Date)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))


class PeriodStatusLog(Base):
    """История смены статусов периодов."""

    __tablename__ = "period_status_log"
    __table_args__ = (
        values_check("dataset_type", PERIOD_STATUS_DATASETS, "dataset_type"),
        values_check("from_status", PERIOD_STATUSES, "from_status"),
        values_check("to_status", PERIOD_STATUSES, "to_status"),
        CheckConstraint("from_status IS DISTINCT FROM to_status", name="status_changed"),
        Index("ix_period_status_log_scope", "dataset_type", "period_id", "changed_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    dataset_type: Mapped[str] = mapped_column(String(32))
    period_id: Mapped[int] = mapped_column(ForeignKey("dim_period.period_id"))
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("import_batch.batch_id"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
