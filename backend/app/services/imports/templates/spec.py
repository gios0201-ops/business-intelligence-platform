"""Спецификации Excel-шаблонов.

Один файл = один `dataset_type` = один будущий `import_batch` (D24). Спецификация —
единственный источник истины о составе колонок: по ней и генерируется файл, и
проверяется загруженный. Технических идентификаторов БД в пользовательских колонках нет.

Версия шаблона — свойство набора данных: большинство шаблонов версии 1, `FIN_FACT` — версии
2 (колонка «Группа», D142), `LIMITS_INPUT` — версии 3 (без «Даты актуальности», D145).
По умолчанию файл старой версии отклоняется целиком; шаблон может объявить прежние версии
поддерживаемыми (`previous_versions`), и тогда состав колонок выбирается по версии файла:
колонка появляется с `since_version` и исчезает после `until_version`. Так старые файлы
продолжают грузиться, а «колонки нет» и «колонка пустая» остаются разными случаями.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from app.services.imports import references

# Версия шаблона по умолчанию; набор с другой версией задаёт её в своей спецификации.
TEMPLATE_VERSION: Final = 1

META_SHEET: Final = "_META"
REFERENCE_SHEET_PREFIX: Final = "_REF_"

# Сколько строк под данные генератор размечает заранее (формат чисел, выпадающие списки).
# Это часть раскладки шаблона: размеченные строки есть на листе даже в пустом файле, и
# разбор обязан их допускать, не считая данными.
DATA_ROWS: Final = 500

META_KEY_TEMPLATE_VERSION: Final = "template_version"
META_KEY_DATASET_TYPE: Final = "dataset_type"
META_KEY_UNIT: Final = "unit"
META_KEY_GENERATED_AT: Final = "generated_at"
META_KEYS: Final = (
    META_KEY_TEMPLATE_VERSION,
    META_KEY_DATASET_TYPE,
    META_KEY_UNIT,
    META_KEY_GENERATED_AT,
)

# Единицы шаблона. MLN_RUB соответствует import_batch.unit; COUNT — численность, для
# которой денежной единицы нет (в import_batch такой батч получает unit = NULL).
UNIT_MLN_RUB: Final = "MLN_RUB"
UNIT_COUNT: Final = "COUNT"
TEMPLATE_UNITS: Final = (UNIT_MLN_RUB, UNIT_COUNT)

# Виды колонок: определяют и преобразование значения, и оформление ячейки.
KIND_DATE: Final = "date"
KIND_PERIOD: Final = "period"
KIND_YEAR: Final = "year"
KIND_MONEY: Final = "money"
KIND_COUNT: Final = "count"
KIND_TEXT: Final = "text"
KIND_REFERENCE: Final = "reference"
KIND_SHIFT: Final = "shift"

# «Отнести к» → сдвиг отчётного периода относительно месяца операции (D15).
SHIFT_PREVIOUS: Final = "Предыдущий месяц"
SHIFT_CURRENT: Final = "Текущий месяц"
SHIFT_NEXT: Final = "Следующий месяц"
SHIFT_LABELS: Final = (SHIFT_PREVIOUS, SHIFT_CURRENT, SHIFT_NEXT)
SHIFT_VALUES: Final[Mapping[str, int]] = MappingProxyType(
    {SHIFT_PREVIOUS: -1, SHIFT_CURRENT: 0, SHIFT_NEXT: 1}
)

# Численность: measure выводится из dataset_type, отдельной колонки в шаблоне нет.
HEADCOUNT_MEASURES: Final[Mapping[str, str]] = MappingProxyType(
    {"HEADCOUNT_PLAN": "PLAN", "HEADCOUNT_FACT": "FACT"}
)

SEVERITY_ERROR: Final = "ERROR"
SEVERITY_WARNING: Final = "WARNING"


class UnknownDatasetTypeError(ValueError):
    """Для набора данных нет шаблона."""


@dataclass(frozen=True, slots=True)
class ColumnSpec:
    """Пользовательская колонка шаблона."""

    key: str
    title: str
    kind: str
    required: bool = True
    reference: str | None = None
    width: int = 20
    hint: str | None = None
    #: Версия шаблона, начиная с которой колонка есть в файле (D142).
    since_version: int = TEMPLATE_VERSION
    #: Последняя версия, в которой колонка ещё есть; `None` — колонку не убирали (D145).
    until_version: int | None = None
    #: Прежние названия той же колонки (D163). Генератор пишет `title`, разбор принимает и
    #: их: файл, скачанный до переименования, продолжает грузиться без правки руками.
    legacy_titles: tuple[str, ...] = ()

    @property
    def accepted_titles(self) -> tuple[str, ...]:
        """Названия колонки, которые разбор считает этой колонкой: текущее и прежние."""
        return (self.title, *self.legacy_titles)


@dataclass(frozen=True, slots=True)
class SheetSpec:
    """Дополнительный лист шаблона со своими колонками и ключом дубликатов.

    `key` связывает лист со сборщиком записей (`normalization`). Лист обязан быть в файле;
    строки на нём необязательны, если `requires_rows = False`.
    """

    key: str
    sheet_title: str
    columns: tuple[ColumnSpec, ...]
    duplicate_key: tuple[str, ...]
    duplicate_severity: str
    requires_rows: bool = False

    @property
    def column_titles(self) -> tuple[str, ...]:
        return tuple(column.title for column in self.columns)

    def column(self, key: str) -> ColumnSpec:
        for column in self.columns:
            if column.key == key:
                return column
        raise KeyError(f"на листе «{self.sheet_title}» нет колонки {key}")


@dataclass(frozen=True, slots=True)
class TemplateSpec:
    """Шаблон одного набора данных.

    `duplicate_key` перечисляет поля НОРМАЛИЗОВАННОЙ записи, а не колонки файла: ключ
    дубликата обязан совпадать с уникальным ограничением целевой таблицы.
    """

    dataset_type: str
    sheet_title: str
    unit: str
    columns: tuple[ColumnSpec, ...]
    duplicate_key: tuple[str, ...]
    duplicate_severity: str
    description: str
    # Поле записи с «Датой актуальности»: в одном файле она обязана быть единственной (D30).
    as_of_date_field: str | None = None
    version: int = TEMPLATE_VERSION
    #: Прежние версии, которые по-прежнему принимаются: у них свой состав колонок (D142).
    previous_versions: tuple[int, ...] = ()
    # Листы после основного; основной лист описывают `sheet_title` и `columns`.
    extra_sheets: tuple[SheetSpec, ...] = ()

    @property
    def column_titles(self) -> tuple[str, ...]:
        return tuple(column.title for column in self.columns)

    @property
    def required_columns(self) -> tuple[ColumnSpec, ...]:
        return tuple(column for column in self.columns if column.required)

    @property
    def supported_versions(self) -> tuple[int, ...]:
        return (*self.previous_versions, self.version)

    def columns_for(self, version: int | None) -> tuple[ColumnSpec, ...]:
        """Колонки версии файла.

        У прежней версии новых колонок в заголовке нет (D142), а у новой нет тех, которые
        из шаблона убрали (D145): состав колонок — свойство версии файла, а не набора данных.
        """
        if version is None:
            return self.columns
        return tuple(
            column
            for column in self.columns
            if column.since_version <= version
            and (column.until_version is None or version <= column.until_version)
        )

    @property
    def current_columns(self) -> tuple[ColumnSpec, ...]:
        """Колонки текущей версии: именно их генерирует шаблон."""
        return self.columns_for(self.version)

    @property
    def reference_kinds(self) -> tuple[str, ...]:
        seen: list[str] = []
        columns = [
            *self.columns,
            *(column for sheet in self.extra_sheets for column in sheet.columns),
        ]
        for column in columns:
            if column.reference is not None and column.reference not in seen:
                seen.append(column.reference)
        return tuple(seen)

    def column(self, key: str) -> ColumnSpec:
        for column in self.columns:
            if column.key == key:
                return column
        raise KeyError(f"в шаблоне {self.dataset_type} нет колонки {key}")


def reference_sheet_name(kind: str) -> str:
    return f"{REFERENCE_SHEET_PREFIX}{kind.upper()}"


_PERIOD_HINT = "Любая дата месяца; период определяется месяцем и годом"

FIN_FACT = TemplateSpec(
    dataset_type="FIN_FACT",
    sheet_title="Финансовый факт",
    unit=UNIT_MLN_RUB,
    description=(
        "Реестр фактических операций. Отчётный период не вводится: он вычисляется из даты "
        "операции и значения «Отнести к» (D15)."
    ),
    columns=(
        ColumnSpec("operation_date", "Дата операции", KIND_DATE, width=16),
        ColumnSpec(
            "group",
            "Группа",
            KIND_REFERENCE,
            reference=references.GROUP,
            width=26,
            hint="Группа категории: файл её не переопределяет, а подтверждает",
            since_version=2,
        ),
        ColumnSpec(
            "category", "Категория", KIND_REFERENCE, reference=references.CATEGORY, width=44
        ),
        ColumnSpec("amount", "Сумма, млн ₽", KIND_MONEY, width=16),
        ColumnSpec(
            "shift",
            "Отнести к",
            KIND_SHIFT,
            width=20,
            hint="Месяц, к которому относится операция",
        ),
        ColumnSpec(
            "site",
            "Площадка",
            KIND_REFERENCE,
            required=False,
            reference=references.SITE,
            width=18,
            hint="Пусто — площадка по умолчанию для категории",
        ),
        ColumnSpec("description", "Описание", KIND_TEXT, required=False, width=40),
    ),
    # fact_finance намеренно не имеет уникального ключа: два одинаковых платежа в один
    # день — допустимая ситуация. Поэтому полное совпадение строк — предупреждение.
    duplicate_key=(
        "operation_date",
        "category_id",
        "site_id",
        "shift_rule",
        "amount_rub",
        "description",
    ),
    duplicate_severity=SEVERITY_WARNING,
    version=2,
    # Файлы версии 1 (без колонки «Группа») грузятся как прежде: группу определяет категория.
    previous_versions=(1,),
)

FIN_PLAN = TemplateSpec(
    dataset_type="FIN_PLAN",
    sheet_title="Финансовый план",
    unit=UNIT_MLN_RUB,
    description=(
        "План на месяц. Пустая категория — план уровня группы (D9). Версия плана "
        "выбирается при загрузке и в файле не хранится."
    ),
    columns=(
        ColumnSpec("period", "Период", KIND_PERIOD, width=14, hint=_PERIOD_HINT),
        ColumnSpec("group", "Группа", KIND_REFERENCE, reference=references.GROUP, width=26),
        ColumnSpec(
            "category",
            "Категория",
            KIND_REFERENCE,
            required=False,
            reference=references.CATEGORY,
            width=44,
            hint="Пусто — план уровня группы",
        ),
        ColumnSpec("amount", "Сумма, млн ₽", KIND_MONEY, width=16),
        ColumnSpec(
            "site", "Площадка", KIND_REFERENCE, required=False, reference=references.SITE, width=18
        ),
    ),
    duplicate_key=("period_id", "group_id", "category_id", "site_id"),
    duplicate_severity=SEVERITY_ERROR,
)


def _headcount_template(dataset_type: str, sheet_title: str, description: str) -> TemplateSpec:
    return TemplateSpec(
        dataset_type=dataset_type,
        sheet_title=sheet_title,
        unit=UNIT_COUNT,
        description=description,
        columns=(
            ColumnSpec("period", "Период", KIND_PERIOD, width=14, hint=_PERIOD_HINT),
            ColumnSpec(
                "personnel_group",
                "Группа персонала",
                KIND_REFERENCE,
                reference=references.PERSONNEL_GROUP,
                width=28,
            ),
            ColumnSpec(
                "value",
                "Значение",
                KIND_COUNT,
                required=False,
                width=14,
                hint="Пусто — значение не предоставлено; 0 — явный ноль",
            ),
        ),
        duplicate_key=("period_id", "personnel_group_id"),
        duplicate_severity=SEVERITY_ERROR,
    )


HEADCOUNT_PLAN = _headcount_template(
    "HEADCOUNT_PLAN",
    "План численности",
    "Плановая численность по группам персонала. Пустое значение не равно нулю.",
)
HEADCOUNT_FACT = _headcount_template(
    "HEADCOUNT_FACT",
    "Факт численности",
    "Фактическая численность по группам персонала. Пустое значение не равно нулю.",
)

OPENING_BALANCE = TemplateSpec(
    dataset_type="OPENING_BALANCE",
    sheet_title="Начальный остаток",
    unit=UNIT_MLN_RUB,
    description="Остаток денежных средств на 1 января указанного года (D14).",
    columns=(
        ColumnSpec("year", "Год", KIND_YEAR, width=10),
        ColumnSpec(
            "site",
            "Площадка",
            KIND_REFERENCE,
            required=False,
            reference=references.SITE,
            width=18,
            hint="Пусто — остаток по организации в целом",
        ),
        ColumnSpec("amount", "Сумма, млн ₽", KIND_MONEY, width=18),
    ),
    duplicate_key=("year", "site_id"),
    duplicate_severity=SEVERITY_ERROR,
)

# Лист лимитов ГГЭ шаблона LIMITS_INPUT v2: один лимит на группу ГГЭ (D115, D117).
GGE_SHEET_KEY: Final = "gge_limits"

LIMITS_INPUT = TemplateSpec(
    dataset_type="LIMITS_INPUT",
    sheet_title="Лимиты",
    unit=UNIT_MLN_RUB,
    version=3,
    previous_versions=(2,),
    description=(
        "Входные значения лимитов года: статьи и лимиты ГГЭ групп. Год загрузки задаёт "
        "пользователь при загрузке, а не файл (D145): «Даты актуальности» в шаблоне нет. "
        "Дата исторического факта относится к самим данным и остаётся в файле. Факт лимитов "
        "не загружается — он считается из финансового факта (D114); «ФОТ хватит на N "
        "месяцев» не используется."
    ),
    columns=(
        ColumnSpec(
            "as_of_date",
            "Дата актуальности",
            KIND_DATE,
            width=18,
            hint="Дата, на которую актуальны значения файла. Одна на файл, вводится значением",
            until_version=2,
        ),
        ColumnSpec(
            "article",
            "Статья лимита",
            KIND_REFERENCE,
            reference=references.LIMIT_ARTICLE,
            width=44,
        ),
        ColumnSpec(
            "budget",
            "Бюджет, млн ₽",
            KIND_MONEY,
            required=False,
            width=18,
            hint="Пусто — бюджет не задан (не ноль)",
        ),
        ColumnSpec(
            "historical_actual",
            "Исторический факт, млн ₽",
            KIND_MONEY,
            required=False,
            width=26,
            hint="Факт оплат до начала года. Пусто — не предоставлен (не ноль)",
        ),
        ColumnSpec(
            "historical_actual_as_of",
            "Дата исторического факта",
            KIND_DATE,
            required=False,
            width=24,
            hint="Не позже даты актуальности, например 01.01.2026",
        ),
        ColumnSpec("note", "Примечание", KIND_TEXT, required=False, width=40),
    ),
    duplicate_key=("limit_article_id",),
    duplicate_severity=SEVERITY_ERROR,
    as_of_date_field="as_of_date",
    extra_sheets=(
        SheetSpec(
            key=GGE_SHEET_KEY,
            sheet_title="Лимиты ГГЭ",
            columns=(
                ColumnSpec(
                    "gge_group",
                    # Заголовок листа и первой колонки совпадают по требованию бизнеса
                    # (D163); прежнее название принимается как псевдоним.
                    "Лимиты ГГЭ",
                    KIND_REFERENCE,
                    reference=references.GGE_GROUP,
                    width=36,
                    legacy_titles=("Группа ГГЭ",),
                ),
                ColumnSpec(
                    "gge_current_limit",
                    "Лимит ГГЭ в текущих ценах, млн ₽",
                    KIND_MONEY,
                    width=32,
                    hint="Значение, с которым сравнивается факт; больше нуля",
                ),
                ColumnSpec(
                    "adjustment",
                    "Корректировка, млн ₽",
                    KIND_MONEY,
                    required=False,
                    width=22,
                    hint="Корректировка источника, уже учтённая в лимите; показывается справочно",
                ),
                ColumnSpec("adjustment_note", "Комментарий", KIND_TEXT, required=False, width=48),
            ),
            duplicate_key=("gge_group_id",),
            duplicate_severity=SEVERITY_ERROR,
        ),
    ),
)

LIMITS_ACTUAL_SNAPSHOT = TemplateSpec(
    dataset_type="LIMITS_ACTUAL_SNAPSHOT",
    sheet_title="Лимиты — факт текущего года",
    unit=UNIT_MLN_RUB,
    description=(
        "ВРЕМЕННЫЙ снимок факта года по статьям лимитов (AR-3). Не источник истины: "
        "используется, пока маппинг статей на категории не подтверждён."
    ),
    columns=(
        ColumnSpec("year", "Год", KIND_YEAR, width=10),
        ColumnSpec("as_of_date", "Дата актуальности", KIND_DATE, width=18),
        ColumnSpec(
            "article",
            "Статья лимита",
            KIND_REFERENCE,
            reference=references.LIMIT_ARTICLE,
            width=44,
        ),
        ColumnSpec("actual_year", "Факт года, млн ₽", KIND_MONEY, width=20),
    ),
    duplicate_key=("limit_article_id",),
    duplicate_severity=SEVERITY_ERROR,
    as_of_date_field="as_of_date",
)

TEMPLATES: Final[Mapping[str, TemplateSpec]] = MappingProxyType(
    {
        template.dataset_type: template
        for template in (
            FIN_FACT,
            FIN_PLAN,
            HEADCOUNT_PLAN,
            HEADCOUNT_FACT,
            OPENING_BALANCE,
            LIMITS_INPUT,
            LIMITS_ACTUAL_SNAPSHOT,
        )
    }
)


def get_template(dataset_type: str) -> TemplateSpec:
    try:
        return TEMPLATES[dataset_type]
    except KeyError as exc:
        raise UnknownDatasetTypeError(dataset_type) from exc
