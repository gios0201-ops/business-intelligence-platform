"""Справочники (измерения) и версии финансового плана."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import CODE_FORMAT_CHECK, Base, values_check

GROUP_KINDS = ("income", "expense")
# OTHER — блок «Прочее» листа «Лимиты» (фаза 2.3B, D115).
LIMIT_SECTIONS = ("PERSONNEL", "TMC", "SUBCONTRACT", "OTHER")
PLAN_VERSION_STATUSES = ("DRAFT", "ACTIVE", "ARCHIVED")


class DimPeriod(Base):
    """Месяц — единица периода; `period_id` = yyyymm."""

    __tablename__ = "dim_period"
    __table_args__ = (
        UniqueConstraint("year", "month", name="uq_dim_period_year_month"),
        CheckConstraint("year BETWEEN 2000 AND 2100", name="year_range"),
        CheckConstraint("month BETWEEN 1 AND 12", name="month_range"),
        CheckConstraint("quarter BETWEEN 1 AND 4", name="quarter_range"),
        CheckConstraint("quarter = (month - 1) / 3 + 1", name="quarter_matches_month"),
        CheckConstraint("period_id = year * 100 + month", name="period_id_format"),
        CheckConstraint("start_date = make_date(year, month, 1)", name="start_date_first_day"),
        CheckConstraint(
            "end_date = (start_date + interval '1 month' - interval '1 day')::date",
            name="end_date_last_day",
        ),
    )

    period_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    year: Mapped[int] = mapped_column(SmallInteger)
    quarter: Mapped[int] = mapped_column(SmallInteger)
    month: Mapped[int] = mapped_column(SmallInteger)
    month_name: Mapped[str] = mapped_column(String(20))
    month_short: Mapped[str] = mapped_column(String(10))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)


class DimSite(Base):
    """Площадка (D7)."""

    __tablename__ = "dim_site"
    __table_args__ = (CheckConstraint(CODE_FORMAT_CHECK, name="code_format"),)

    site_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())


class DimGroup(Base):
    """Группа статей: доход или одна из групп расходов."""

    __tablename__ = "dim_group"
    __table_args__ = (
        CheckConstraint(CODE_FORMAT_CHECK, name="code_format"),
        values_check("kind", GROUP_KINDS, "kind"),
    )

    group_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16))
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))

    categories: Mapped[list["DimCategory"]] = relationship(back_populates="group")


class DimCategory(Base):
    """Статья (категория) BI; доход/расход определяется группой."""

    __tablename__ = "dim_category"
    __table_args__ = (
        UniqueConstraint("group_id", "name", name="uq_dim_category_group_name"),
        # Цель составного FK из fact_plan_finance: категория обязана принадлежать группе строки.
        UniqueConstraint("category_id", "group_id", name="uq_dim_category_id_group"),
        CheckConstraint(CODE_FORMAT_CHECK, name="code_format"),
    )

    category_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("dim_group.group_id"))
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    # Статья-остаток в источнике (D5); автоматического расчёта нет.
    is_residual: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Площадка по умолчанию для шаблона без колонки площадки (AR-2).
    default_site_id: Mapped[int | None] = mapped_column(ForeignKey("dim_site.site_id"))

    group: Mapped[DimGroup] = relationship(back_populates="categories")
    default_site: Mapped[DimSite | None] = relationship()


class DimPersonnelGroup(Base):
    """Группа персонала; иерархия произвольной глубины через parent_id (D16.a)."""

    __tablename__ = "dim_personnel_group"
    __table_args__ = (
        CheckConstraint(CODE_FORMAT_CHECK, name="code_format"),
        CheckConstraint(
            "parent_id IS NULL OR parent_id <> personnel_group_id", name="not_own_parent"
        ),
    )

    personnel_group_id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("dim_personnel_group.personnel_group_id")
    )
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())

    parent: Mapped["DimPersonnelGroup | None"] = relationship(
        back_populates="children", remote_side="DimPersonnelGroup.personnel_group_id"
    )
    children: Mapped[list["DimPersonnelGroup"]] = relationship(back_populates="parent")


class DimGgeGroup(Base):
    """Группа лимита ГГЭ (D115): один лимит ГГЭ покрывает одну или несколько статей лимитов.

    Состав группы — справочные данные (`dim_limit_article.gge_group_id`), значение лимита —
    загрузка `LIMITS_INPUT` (`fact_gge_limit_input`). Сумм здесь нет.
    """

    __tablename__ = "dim_gge_group"
    __table_args__ = (CheckConstraint(CODE_FORMAT_CHECK, name="code_format"),)

    gge_group_id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    # Название — ключ поиска в шаблоне загрузки, поэтому уникально.
    name: Mapped[str] = mapped_column(String(200), unique=True)
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())


class DimLimitArticle(Base):
    """Статья бюджетного лимита (лист «Лимиты»)."""

    __tablename__ = "dim_limit_article"
    __table_args__ = (
        CheckConstraint(CODE_FORMAT_CHECK, name="code_format"),
        values_check("section", LIMIT_SECTIONS, "section"),
    )

    limit_article_id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    section: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    # Группа лимита ГГЭ; NULL — у статьи нет лимита ГГЭ (СМР, аренда лесов).
    gge_group_id: Mapped[int | None] = mapped_column(ForeignKey("dim_gge_group.gge_group_id"))


class PlanVersion(Base):
    """Версия финансового плана (D10). Workflow согласования не реализуется."""

    __tablename__ = "plan_version"
    __table_args__ = (
        UniqueConstraint("year", "name", name="uq_plan_version_year_name"),
        # Код уникален в пределах года: одна и та же версия плана может повторяться по годам.
        UniqueConstraint("year", "code", name="uq_plan_version_year_code"),
        CheckConstraint("year BETWEEN 2000 AND 2100", name="year_range"),
        CheckConstraint(CODE_FORMAT_CHECK, name="code_format"),
        values_check("status", PLAN_VERSION_STATUSES, "status"),
        # Не больше одной ACTIVE версии плана на год.
        Index(
            "uq_plan_version_active_year",
            "year",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
    )

    plan_version_id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    year: Mapped[int] = mapped_column(SmallInteger)
    # code — стабильный технический идентификатор, name — человекочитаемое название,
    # source_note — описание происхождения версии (D33).
    code: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    source_note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), server_default=text("'DRAFT'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activated_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.user_id"))
    #: Снимок автора на момент его удаления: ссылка обнуляется, история остаётся читаемой (D148).
    activated_by_email: Mapped[str | None] = mapped_column(String(320))
