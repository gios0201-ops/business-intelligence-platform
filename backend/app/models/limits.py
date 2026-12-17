"""Бюджетные лимиты: входные значения, временный снимок факта и маппинг на категории (AR-3)."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    false,
    literal_column,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

VALIDITY_RANGE = "daterange(valid_from, valid_to, '[]')"


class FactLimitInput(Base):
    """Входные значения лимита статьи.

    `as_of_date` — «Дата актуальности» файла прежней версии шаблона. У шаблона версии 3 её
    нет: год загрузки задаёт пользователь, а актуальность в BI стала параметром
    представления (D145, D147), поэтому колонка необязательная.
    """

    __tablename__ = "fact_limit_input"
    __table_args__ = (
        UniqueConstraint("import_batch_id", "limit_article_id", name="uq_fact_limit_input_row"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batch.batch_id"))
    limit_article_id: Mapped[int] = mapped_column(ForeignKey("dim_limit_article.limit_article_id"))
    as_of_date: Mapped[date | None] = mapped_column(Date)
    budget_rub: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    gge_current_limit_rub: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    historical_actual_rub: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    historical_actual_as_of: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)


class FactGgeLimitInput(Base):
    """Лимит ГГЭ группы в загрузке `LIMITS_INPUT` (лист «Лимиты ГГЭ», D115, D117).

    `gge_current_limit_rub` — значение, с которым сравнивается факт (как в источнике, уже
    с учётом корректировки); `adjustment_rub` и `adjustment_note` — корректировка источника,
    показываемая пользователю. Корректировка ничего не пересчитывает.
    """

    __tablename__ = "fact_gge_limit_input"
    __table_args__ = (
        UniqueConstraint("import_batch_id", "gge_group_id", name="uq_fact_gge_limit_input_row"),
        CheckConstraint("gge_current_limit_rub > 0", name="limit_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batch.batch_id"))
    gge_group_id: Mapped[int] = mapped_column(ForeignKey("dim_gge_group.gge_group_id"))
    gge_current_limit_rub: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    adjustment_rub: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    adjustment_note: Mapped[str | None] = mapped_column(Text)


class FactLimitActualSnapshot(Base):
    """ВРЕМЕННАЯ модель MVP: снимок факта года по статье лимита.

    Не является источником истины. Используется только для статей без подтверждённого
    маппинга; целевой источник текущего факта — fact_finance через map_limit_article_category.
    """

    __tablename__ = "fact_limit_actual_snapshot"
    __table_args__ = (
        UniqueConstraint(
            "import_batch_id", "limit_article_id", name="uq_fact_limit_actual_snapshot_row"
        ),
        CheckConstraint("year BETWEEN 2000 AND 2100", name="year_range"),
        {
            "comment": "TEMPORARY MVP snapshot of limit actuals; not a source of truth (AR-3)",
        },
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batch.batch_id"))
    limit_article_id: Mapped[int] = mapped_column(ForeignKey("dim_limit_article.limit_article_id"))
    year: Mapped[int] = mapped_column(SmallInteger)
    as_of_date: Mapped[date] = mapped_column(Date)
    actual_year_rub: Mapped[Decimal] = mapped_column(Numeric(18, 2))


class MapLimitArticleCategory(Base):
    """Сопоставление статьи лимита категориям BI. Неподтверждённое правило не используется."""

    __tablename__ = "map_limit_article_category"
    __table_args__ = (
        CheckConstraint("share > 0 AND share <= 1", name="share_range"),
        CheckConstraint("valid_to IS NULL OR valid_from <= valid_to", name="valid_range"),
        CheckConstraint("NOT is_confirmed OR confirmed_at IS NOT NULL", name="confirmed_at"),
        # Одна и та же категория (с площадкой) не повторяется в статье в пересекающихся интервалах.
        ExcludeConstraint(
            ("limit_article_id", "="),
            ("category_id", "="),
            (literal_column("coalesce(site_id, 0)"), "="),
            (literal_column(VALIDITY_RANGE), "&&"),
            name="ex_map_limit_article_category_dup",
            using="gist",
        ),
        # Категория целиком (share = 1) не входит одновременно в две статьи лимитов.
        ExcludeConstraint(
            ("category_id", "="),
            (literal_column("coalesce(site_id, 0)"), "="),
            (literal_column(VALIDITY_RANGE), "&&"),
            name="ex_map_limit_article_category_full",
            using="gist",
            where=text("share = 1"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    limit_article_id: Mapped[int] = mapped_column(ForeignKey("dim_limit_article.limit_article_id"))
    category_id: Mapped[int] = mapped_column(ForeignKey("dim_category.category_id"))
    site_id: Mapped[int | None] = mapped_column(ForeignKey("dim_site.site_id"))
    share: Mapped[Decimal] = mapped_column(Numeric(7, 6), server_default=text("1"))
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
