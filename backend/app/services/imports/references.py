"""Справочники импорта: чтение из БД и поиск записи по отображаемому названию.

Пользователь в шаблоне работает только с названиями — идентификаторов БД в файле нет.
Схема гарантирует уникальность только технического `code`; название уникально лишь в
пределах группы (`uq_dim_category_group_name`). Поэтому одноимённые записи не
«разрешаются» произвольным выбором: поиск возвращает код ошибки `AMBIGUOUS_*`, и строка
отклоняется. Это осознанный отказ от неоднозначного сопоставления.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from types import MappingProxyType
from typing import Final, Literal

from sqlalchemy import Connection, select

from app.models.dimensions import (
    DimCategory,
    DimGgeGroup,
    DimGroup,
    DimLimitArticle,
    DimPeriod,
    DimPersonnelGroup,
    DimSite,
)
from app.models.limits import MapLimitArticleCategory
from app.services.imports import errors

# Виды справочников; значение используется и в имени скрытого листа (_REF_<KIND>).
CATEGORY: Final = "category"
GROUP: Final = "group"
SITE: Final = "site"
PERSONNEL_GROUP: Final = "personnel_group"
LIMIT_ARTICLE: Final = "limit_article"
GGE_GROUP: Final = "gge_group"
KINDS: Final = (CATEGORY, GROUP, SITE, PERSONNEL_GROUP, LIMIT_ARTICLE, GGE_GROUP)

UNKNOWN_CODES: Final[Mapping[str, str]] = MappingProxyType(
    {
        CATEGORY: errors.UNKNOWN_CATEGORY,
        GROUP: errors.UNKNOWN_GROUP,
        SITE: errors.UNKNOWN_SITE,
        PERSONNEL_GROUP: errors.UNKNOWN_PERSONNEL_GROUP,
        LIMIT_ARTICLE: errors.UNKNOWN_LIMIT_ARTICLE,
        GGE_GROUP: errors.UNKNOWN_GGE_GROUP,
    }
)
AMBIGUOUS_CODES: Final[Mapping[str, str]] = MappingProxyType(
    {
        CATEGORY: errors.AMBIGUOUS_CATEGORY,
        GROUP: errors.AMBIGUOUS_GROUP,
        SITE: errors.AMBIGUOUS_SITE,
        PERSONNEL_GROUP: errors.AMBIGUOUS_PERSONNEL_GROUP,
        LIMIT_ARTICLE: errors.AMBIGUOUS_LIMIT_ARTICLE,
        GGE_GROUP: errors.AMBIGUOUS_GGE_GROUP,
    }
)
# У dim_group нет признака активности — записи группы всегда активны.
INACTIVE_CODES: Final[Mapping[str, str]] = MappingProxyType(
    {
        CATEGORY: errors.INACTIVE_CATEGORY,
        SITE: errors.INACTIVE_SITE,
        PERSONNEL_GROUP: errors.INACTIVE_PERSONNEL_GROUP,
        LIMIT_ARTICLE: errors.INACTIVE_LIMIT_ARTICLE,
        GGE_GROUP: errors.INACTIVE_GGE_GROUP,
    }
)

KIND_TITLES: Final[Mapping[str, str]] = MappingProxyType(
    {
        CATEGORY: "категория",
        GROUP: "группа",
        SITE: "площадка",
        PERSONNEL_GROUP: "группа персонала",
        LIMIT_ARTICLE: "статья лимита",
        GGE_GROUP: "группа ГГЭ",
    }
)

# Состояние маппинга статьи лимита на категории на дату (D114).
MappingStatus = Literal["CONFIRMED", "UNCONFIRMED", "MISSING"]
MAPPING_CONFIRMED: Final = "CONFIRMED"
MAPPING_UNCONFIRMED: Final = "UNCONFIRMED"
MAPPING_MISSING: Final = "MISSING"

# BOM и символы нулевой ширины: str.strip() их не убирает, а при копировании из внешних
# систем они появляются регулярно. Внутренние пробелы не трогаются никогда.
_INVISIBLE: Final = "﻿​‌‍"


def normalize_name(value: str) -> str:
    """Ключ поиска: обрезка внешних пробелов и невидимых символов, регистр не учитывается.

    Внутренние пробелы сохраняются: «Прочие  расходы» и «Прочие расходы» — разные значения,
    и второе не подставляется вместо первого молча.
    """
    return value.strip().strip(_INVISIBLE).strip().casefold()


@dataclass(frozen=True, slots=True)
class ReferenceItem:
    """Запись справочника в том виде, в каком её использует импорт."""

    id: int
    code: str
    name: str
    is_active: bool = True
    # Только для категорий.
    group_id: int | None = None
    default_site_id: int | None = None
    # Только для групп: «income» или «expense» (`dim_group.kind`). Нужен предупреждению об
    # отрицательном расходе (D142).
    kind: str | None = None
    # Только для статей лимитов: раздел листа «Лимиты» и группа ГГЭ (NULL — без ГГЭ).
    section: str | None = None
    gge_group_id: int | None = None


@dataclass(frozen=True, slots=True)
class LimitMappingItem:
    """Строка маппинга статьи лимита на категорию (`map_limit_article_category`)."""

    category_id: int
    category_name: str
    valid_from: date
    valid_to: date | None
    is_confirmed: bool

    def valid_on(self, moment: date) -> bool:
        return self.valid_from <= moment and (self.valid_to is None or moment <= self.valid_to)


@dataclass(frozen=True, slots=True)
class ReferenceSet:
    """Справочник одного вида с поиском по названию."""

    kind: str
    items: tuple[ReferenceItem, ...]
    by_name: Mapping[str, tuple[ReferenceItem, ...]]

    @classmethod
    def build(cls, kind: str, items: Iterable[ReferenceItem]) -> "ReferenceSet":
        ordered = tuple(items)
        index: dict[str, list[ReferenceItem]] = {}
        for item in ordered:
            index.setdefault(normalize_name(item.name), []).append(item)
        return cls(
            kind=kind,
            items=ordered,
            by_name=MappingProxyType({key: tuple(value) for key, value in index.items()}),
        )

    @property
    def active_items(self) -> tuple[ReferenceItem, ...]:
        return tuple(item for item in self.items if item.is_active)

    @property
    def display_names(self) -> tuple[str, ...]:
        """Названия активных записей для выпадающего списка — в порядке справочника."""
        return tuple(item.name for item in self.active_items)

    def by_id(self, item_id: int) -> ReferenceItem | None:
        return next((item for item in self.items if item.id == item_id), None)

    def lookup(self, name: str) -> tuple[ReferenceItem | None, str | None]:
        """Ищет запись по названию.

        Возвращает пару «запись, код ошибки». Неактивная запись возвращается вместе с
        кодом ошибки: вызывающий код сначала проверяет код.
        """
        matches = self.by_name.get(normalize_name(name), ())
        if not matches:
            return None, UNKNOWN_CODES[self.kind]
        active = tuple(item for item in matches if item.is_active)
        if len(active) == 1:
            return active[0], None
        if len(active) > 1:
            return None, AMBIGUOUS_CODES[self.kind]
        if len(matches) > 1:
            return None, AMBIGUOUS_CODES[self.kind]
        return matches[0], INACTIVE_CODES.get(self.kind, UNKNOWN_CODES[self.kind])


def _empty_gge_groups() -> ReferenceSet:
    return ReferenceSet.build(GGE_GROUP, ())


def _no_mappings() -> Mapping[int, tuple[LimitMappingItem, ...]]:
    return MappingProxyType({})


@dataclass(frozen=True, slots=True)
class ReferenceData:
    """Все справочники, нужные генератору шаблонов и парсеру."""

    categories: ReferenceSet
    groups: ReferenceSet
    sites: ReferenceSet
    personnel_groups: ReferenceSet
    limit_articles: ReferenceSet
    period_ids: frozenset[int]
    gge_groups: ReferenceSet = field(default_factory=_empty_gge_groups)
    # Маппинг статей лимитов на категории: `limit_article_id` → строки маппинга.
    limit_mappings: Mapping[int, tuple[LimitMappingItem, ...]] = field(default_factory=_no_mappings)

    def limit_mapping(
        self, limit_article_id: int, moment: date
    ) -> tuple[MappingStatus, tuple[LimitMappingItem, ...]]:
        """Маппинг статьи, действующий на дату, и его состояние (D114).

        Статья без действующих строк — `MISSING`; хотя бы одна неподтверждённая строка —
        `UNCONFIRMED`: неподтверждённое правило не используется.
        """
        rows = tuple(
            row for row in self.limit_mappings.get(limit_article_id, ()) if row.valid_on(moment)
        )
        if not rows:
            return "MISSING", rows
        if not all(row.is_confirmed for row in rows):
            return "UNCONFIRMED", rows
        return "CONFIRMED", rows

    def set_for(self, kind: str) -> ReferenceSet:
        match kind:
            case _ if kind == CATEGORY:
                return self.categories
            case _ if kind == GROUP:
                return self.groups
            case _ if kind == SITE:
                return self.sites
            case _ if kind == PERSONNEL_GROUP:
                return self.personnel_groups
            case _ if kind == LIMIT_ARTICLE:
                return self.limit_articles
            case _ if kind == GGE_GROUP:
                return self.gge_groups
        raise ValueError(f"неизвестный справочник: {kind}")


def load_reference_data(connection: Connection) -> ReferenceData:
    """Читает справочники из БД. Только чтение: импорт на этапе 4A ничего не пишет."""
    categories = connection.execute(
        select(
            DimCategory.category_id,
            DimCategory.code,
            DimCategory.name,
            DimCategory.is_active,
            DimCategory.group_id,
            DimCategory.default_site_id,
        ).order_by(DimCategory.group_id, DimCategory.sort_order, DimCategory.category_id)
    ).all()
    groups = connection.execute(
        select(DimGroup.group_id, DimGroup.code, DimGroup.name, DimGroup.kind).order_by(
            DimGroup.sort_order, DimGroup.group_id
        )
    ).all()
    sites = connection.execute(
        select(DimSite.site_id, DimSite.code, DimSite.name, DimSite.is_active).order_by(
            DimSite.sort_order, DimSite.site_id
        )
    ).all()
    personnel_groups = connection.execute(
        select(
            DimPersonnelGroup.personnel_group_id,
            DimPersonnelGroup.code,
            DimPersonnelGroup.name,
            DimPersonnelGroup.is_active,
        ).order_by(DimPersonnelGroup.sort_order, DimPersonnelGroup.personnel_group_id)
    ).all()
    limit_articles = connection.execute(
        select(
            DimLimitArticle.limit_article_id,
            DimLimitArticle.code,
            DimLimitArticle.name,
            DimLimitArticle.is_active,
            DimLimitArticle.section,
            DimLimitArticle.gge_group_id,
        ).order_by(DimLimitArticle.sort_order, DimLimitArticle.limit_article_id)
    ).all()
    gge_groups = connection.execute(
        select(
            DimGgeGroup.gge_group_id,
            DimGgeGroup.code,
            DimGgeGroup.name,
            DimGgeGroup.is_active,
        ).order_by(DimGgeGroup.sort_order, DimGgeGroup.gge_group_id)
    ).all()
    mapping_rows = connection.execute(
        select(
            MapLimitArticleCategory.limit_article_id,
            MapLimitArticleCategory.category_id,
            DimCategory.name,
            MapLimitArticleCategory.valid_from,
            MapLimitArticleCategory.valid_to,
            MapLimitArticleCategory.is_confirmed,
        )
        .join(DimCategory, DimCategory.category_id == MapLimitArticleCategory.category_id)
        .order_by(
            MapLimitArticleCategory.limit_article_id,
            DimCategory.sort_order,
            MapLimitArticleCategory.category_id,
        )
    ).all()
    mappings: dict[int, list[LimitMappingItem]] = {}
    for row in mapping_rows:
        mappings.setdefault(row.limit_article_id, []).append(
            LimitMappingItem(
                category_id=row.category_id,
                category_name=row.name,
                valid_from=row.valid_from,
                valid_to=row.valid_to,
                is_confirmed=row.is_confirmed,
            )
        )
    period_ids = connection.execute(select(DimPeriod.period_id)).scalars().all()

    return ReferenceData(
        categories=ReferenceSet.build(
            CATEGORY,
            (
                ReferenceItem(
                    id=row.category_id,
                    code=row.code,
                    name=row.name,
                    is_active=row.is_active,
                    group_id=row.group_id,
                    default_site_id=row.default_site_id,
                )
                for row in categories
            ),
        ),
        groups=ReferenceSet.build(
            GROUP,
            (
                ReferenceItem(id=row.group_id, code=row.code, name=row.name, kind=row.kind)
                for row in groups
            ),
        ),
        sites=ReferenceSet.build(
            SITE,
            (
                ReferenceItem(id=row.site_id, code=row.code, name=row.name, is_active=row.is_active)
                for row in sites
            ),
        ),
        personnel_groups=ReferenceSet.build(
            PERSONNEL_GROUP,
            (
                ReferenceItem(
                    id=row.personnel_group_id,
                    code=row.code,
                    name=row.name,
                    is_active=row.is_active,
                )
                for row in personnel_groups
            ),
        ),
        limit_articles=ReferenceSet.build(
            LIMIT_ARTICLE,
            (
                ReferenceItem(
                    id=row.limit_article_id,
                    code=row.code,
                    name=row.name,
                    is_active=row.is_active,
                    section=row.section,
                    gge_group_id=row.gge_group_id,
                )
                for row in limit_articles
            ),
        ),
        period_ids=frozenset(period_ids),
        gge_groups=ReferenceSet.build(
            GGE_GROUP,
            (
                ReferenceItem(
                    id=row.gge_group_id, code=row.code, name=row.name, is_active=row.is_active
                )
                for row in gge_groups
            ),
        ),
        limit_mappings=MappingProxyType(
            {article_id: tuple(items) for article_id, items in mappings.items()}
        ),
    )
