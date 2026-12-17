"""Сборка нормализованных записей из разобранных значений строки.

Здесь остаются правила, которые нельзя проверить по одной ячейке: отчётный период со
сдвигом, происхождение площадки, принадлежность категории группе, дубликаты и уровни
плана. Записи никуда не сохраняются — этап 4A в БД не пишет.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, Final, Protocol

from app.services.imports import errors
from app.services.imports import references as reference_kinds
from app.services.imports.references import (
    MAPPING_CONFIRMED,
    MAPPING_MISSING,
    ReferenceData,
    ReferenceItem,
)
from app.services.imports.templates import spec
from app.services.imports.templates.records import (
    SITE_SOURCE_CATEGORY_DEFAULT,
    SITE_SOURCE_EXPLICIT,
    FinanceFactRecord,
    GgeLimitInputRecord,
    HeadcountRecord,
    ImportRecord,
    LimitActualSnapshotRecord,
    LimitInputRecord,
    OpeningBalanceRecord,
    PlanFinanceRecord,
)
from app.services.imports.validation import SEVERITY_WARNING, ValidationResult

# Группа расходов: только у таких строк отрицательная сумма — повод предупредить (D142).
GROUP_KIND_EXPENSE: Final = "expense"


def shifted_period_id(operation_date: date, shift_rule: int) -> int:
    """Отчётный период с учётом «Отнести к» и перехода через год (D15).

    Повторяет инвариант CHECK `ck_fact_finance_period_matches_shift`.
    """
    month = operation_date.month + shift_rule
    year = operation_date.year
    if month == 0:
        return (year - 1) * 100 + 12
    if month == 13:
        return (year + 1) * 100 + 1
    return year * 100 + month


def _check_period(
    period_id: int,
    references: ReferenceData,
    *,
    row_no: int,
    sheet: str,
    column: str,
    result: ValidationResult,
) -> bool:
    if period_id in references.period_ids:
        return True
    result.add(
        errors.UNKNOWN_PERIOD,
        f"период {period_id // 100}-{period_id % 100:02d} отсутствует в календаре периодов",
        sheet=sheet,
        row=row_no,
        column=column,
        raw_value=period_id,
    )
    return False


def scope_period_id(year: int) -> int:
    """Период, которым годовой набор входит в область действия загрузки, — январь года.

    Повторяет правило `application.scope.covered_periods` для `YEAR_DATASETS` и
    `AS_OF_DATASETS`: именно это значение попадает в `import_batch.period_from/period_to`
    и обязано существовать в календаре.
    """
    return year * 100 + 1


def _check_scope_year(
    year: int,
    references: ReferenceData,
    *,
    row_no: int,
    sheet: str,
    column: str | None,
    result: ValidationResult,
) -> bool:
    """Календарь для наборов без месячной детализации: проверяется год целиком."""
    if scope_period_id(year) in references.period_ids:
        return True
    result.add(
        errors.UNKNOWN_PERIOD,
        f"год {year} отсутствует в календаре периодов",
        sheet=sheet,
        row=row_no,
        column=column,
        raw_value=year,
    )
    return False


def _warn_negative(
    value: Any,
    *,
    row_no: int,
    sheet: str,
    column: str,
    result: ValidationResult,
) -> None:
    if value is not None and value < 0:
        result.add(
            errors.NEGATIVE_AMOUNT,
            "отрицательная сумма: проверьте, что это корректировка",
            severity=SEVERITY_WARNING,
            sheet=sheet,
            row=row_no,
            column=column,
            raw_value=value,
        )


def _group_of(
    category: ReferenceItem,
    explicit: ReferenceItem | None,
    references: ReferenceData,
) -> ReferenceItem | None:
    """Группа строки: указанная в файле (v2) или выведенная из категории (v1)."""
    if explicit is not None:
        return explicit
    if category.group_id is None:
        return None
    return references.set_for(reference_kinds.GROUP).by_id(category.group_id)


def _warn_negative_expense(
    amount: Any,
    *,
    category: ReferenceItem,
    group: ReferenceItem | None,
    row_no: int,
    sheet: str,
    column: str,
    result: ValidationResult,
) -> bool:
    """Предупреждает об отрицательном расходе; сумму не исправляет (D142).

    Отрицательный расход иногда законен (сторно, корректировка), поэтому это предупреждение,
    а не ошибка: знак меняет экономист в файле, а не импорт.
    """
    if amount is None or amount >= 0 or group is None or group.kind != GROUP_KIND_EXPENSE:
        return False
    result.add(
        errors.NEGATIVE_EXPENSE_AMOUNT,
        f"отрицательная сумма расхода по категории «{category.name}» "
        f"(группа «{group.name}»): проверьте знак",
        severity=SEVERITY_WARNING,
        sheet=sheet,
        row=row_no,
        column=column,
        raw_value=amount,
    )
    return True


def _build_finance_fact(
    values: Mapping[str, Any],
    *,
    row_no: int,
    sheet: str,
    template: spec.TemplateSpec,
    references: ReferenceData,
    result: ValidationResult,
) -> FinanceFactRecord | None:
    category: ReferenceItem = values["category"]
    # Колонка «Группа» есть только в шаблоне версии 2 (D142); в файле версии 1 её нет.
    declared_group: ReferenceItem | None = values.get("group")
    site: ReferenceItem | None = values.get("site")
    operation_date: date = values["operation_date"]
    shift_rule: int = values["shift"]

    period_id = shifted_period_id(operation_date, shift_rule)
    ok = _check_period(
        period_id,
        references,
        row_no=row_no,
        sheet=sheet,
        column=template.column("operation_date").title,
        result=result,
    )

    # Справочник категорий остаётся источником истины: файл группу не переопределяет, а
    # подтверждает. Расхождение — противоречие внутри строки, поэтому это ошибка (D142).
    group = _group_of(category, declared_group, references)
    if declared_group is not None and category.group_id != declared_group.id:
        expected = (
            references.set_for(reference_kinds.GROUP).by_id(category.group_id)
            if category.group_id is not None
            else None
        )
        expected_name = "—" if expected is None else expected.name
        result.add(
            errors.CATEGORY_GROUP_MISMATCH,
            f"указана группа «{declared_group.name}», но категория «{category.name}» "
            f"относится к группе «{expected_name}»",
            sheet=sheet,
            row=row_no,
            column=template.column("group").title,
            raw_value=declared_group.name,
        )
        ok = False

    if site is not None:
        site_id, site_source = site.id, SITE_SOURCE_EXPLICIT
    elif category.default_site_id is not None:
        site_id, site_source = category.default_site_id, SITE_SOURCE_CATEGORY_DEFAULT
    else:
        result.add(
            errors.MISSING_SITE,
            f"площадка не указана, а у категории «{category.name}» нет площадки по умолчанию",
            sheet=sheet,
            row=row_no,
            column=template.column("site").title,
        )
        return None

    amount_column = template.column("amount").title
    warned = _warn_negative_expense(
        values["amount"],
        category=category,
        group=group,
        row_no=row_no,
        sheet=sheet,
        column=amount_column,
        result=result,
    )
    if not warned:
        _warn_negative(
            values["amount"],
            row_no=row_no,
            sheet=sheet,
            column=amount_column,
            result=result,
        )
    if not ok:
        return None
    return FinanceFactRecord(
        row_no=row_no,
        period_id=period_id,
        operation_date=operation_date,
        shift_rule=shift_rule,
        category_id=category.id,
        site_id=site_id,
        site_source=site_source,
        amount_rub=values["amount"],
        description=values.get("description"),
    )


def _build_plan_finance(
    values: Mapping[str, Any],
    *,
    row_no: int,
    sheet: str,
    template: spec.TemplateSpec,
    references: ReferenceData,
    result: ValidationResult,
) -> PlanFinanceRecord | None:
    group: ReferenceItem = values["group"]
    category: ReferenceItem | None = values.get("category")
    site: ReferenceItem | None = values.get("site")
    period_id: int = values["period"]

    ok = _check_period(
        period_id,
        references,
        row_no=row_no,
        sheet=sheet,
        column=template.column("period").title,
        result=result,
    )
    if category is not None and category.group_id != group.id:
        result.add(
            errors.CATEGORY_GROUP_MISMATCH,
            f"категория «{category.name}» не относится к группе «{group.name}»",
            sheet=sheet,
            row=row_no,
            column=template.column("category").title,
            raw_value=category.name,
        )
        ok = False

    _warn_negative(
        values["amount"],
        row_no=row_no,
        sheet=sheet,
        column=template.column("amount").title,
        result=result,
    )
    if not ok:
        return None
    return PlanFinanceRecord(
        row_no=row_no,
        period_id=period_id,
        group_id=group.id,
        category_id=category.id if category else None,
        site_id=site.id if site else None,
        amount_rub=values["amount"],
    )


def _build_headcount(
    values: Mapping[str, Any],
    *,
    row_no: int,
    sheet: str,
    template: spec.TemplateSpec,
    references: ReferenceData,
    result: ValidationResult,
) -> HeadcountRecord | None:
    personnel_group: ReferenceItem = values["personnel_group"]
    period_id: int = values["period"]
    if not _check_period(
        period_id,
        references,
        row_no=row_no,
        sheet=sheet,
        column=template.column("period").title,
        result=result,
    ):
        return None

    value = values.get("value")
    if value is None:
        result.add(
            errors.PARTIAL_ROW,
            "значение не заполнено: строка будет загружена как «нет данных», а не как ноль",
            severity=SEVERITY_WARNING,
            sheet=sheet,
            row=row_no,
            column=template.column("value").title,
        )
    return HeadcountRecord(
        row_no=row_no,
        period_id=period_id,
        personnel_group_id=personnel_group.id,
        measure=spec.HEADCOUNT_MEASURES[template.dataset_type],
        value=value,
    )


def _build_opening_balance(
    values: Mapping[str, Any],
    *,
    row_no: int,
    sheet: str,
    template: spec.TemplateSpec,
    references: ReferenceData,
    result: ValidationResult,
) -> OpeningBalanceRecord | None:
    site: ReferenceItem | None = values.get("site")
    year: int = values["year"]
    ok = _check_scope_year(
        year,
        references,
        row_no=row_no,
        sheet=sheet,
        column=template.column("year").title,
        result=result,
    )
    _warn_negative(
        values["amount"],
        row_no=row_no,
        sheet=sheet,
        column=template.column("amount").title,
        result=result,
    )
    if not ok:
        return None
    return OpeningBalanceRecord(
        row_no=row_no,
        year=year,
        site_id=site.id if site else None,
        balance_date=date(year, 1, 1),
        amount_rub=values["amount"],
    )


def _build_limit_input(
    values: Mapping[str, Any],
    *,
    row_no: int,
    sheet: str,
    template: spec.TemplateSpec,
    references: ReferenceData,
    result: ValidationResult,
    upload_year: int | None = None,
) -> LimitInputRecord | None:
    """Статья листа «Лимиты» (D117, D145). Пустые значения остаются NULL, не нулём.

    Год загрузки берётся у пользователя (`upload_year`). У файла прежней версии он есть и в
    «Дате актуальности»: если они расходятся, это ошибка, а не молчаливый выбор одного из
    двух. У файла версии 3 «Даты актуальности» нет, и год известен только от пользователя.
    """
    article: ReferenceItem = values["article"]
    as_of_date: date | None = values.get("as_of_date")
    year_column = None if as_of_date is None else template.column("as_of_date").title
    if as_of_date is None:
        if upload_year is None:
            # Обычно проверено до разбора строк; здесь — защита от разбора без года.
            result.add(
                errors.LIMITS_YEAR_REQUIRED,
                "год загрузки лимитов не задан",
                sheet=sheet,
                row=row_no,
            )
            return None
        year = upload_year
        ok = True
    else:
        year = as_of_date.year
        ok = True
        if upload_year is not None and upload_year != year:
            result.add(
                errors.LIMITS_YEAR_MISMATCH,
                f"год загрузки {upload_year} не совпадает с годом даты актуальности "
                f"{as_of_date:%d.%m.%Y}",
                sheet=sheet,
                row=row_no,
                column=year_column,
                raw_value=f"{as_of_date:%d.%m.%Y}",
            )
            ok = False
    ok = (
        _check_scope_year(
            year,
            references,
            row_no=row_no,
            sheet=sheet,
            column=year_column,
            result=result,
        )
        and ok
    )

    budget = values.get("budget")
    budget_title = template.column("budget").title
    if budget is None:
        result.add(
            errors.BUDGET_MISSING,
            "бюджет статьи не задан: остаток бюджета по ней не будет рассчитан",
            severity=SEVERITY_WARNING,
            sheet=sheet,
            row=row_no,
            column=budget_title,
        )
    elif budget < 0:
        result.add(
            errors.INVALID_BUDGET,
            "бюджет статьи не может быть отрицательным",
            sheet=sheet,
            row=row_no,
            column=budget_title,
            raw_value=budget,
        )
        ok = False

    historical = values.get("historical_actual")
    historical_title = template.column("historical_actual").title
    if historical is None:
        result.add(
            errors.HISTORICAL_ACTUAL_MISSING,
            "исторический факт не задан: накопленный факт статьи не будет рассчитан",
            severity=SEVERITY_WARNING,
            sheet=sheet,
            row=row_no,
            column=historical_title,
        )
    else:
        _warn_negative(
            historical, row_no=row_no, sheet=sheet, column=historical_title, result=result
        )

    # Граница исторического факта: дата актуальности файла v2, иначе конец года загрузки.
    historical_limit = as_of_date if as_of_date is not None else date(year, 12, 31)
    historical_as_of = values.get("historical_actual_as_of")
    if historical_as_of is not None and historical_as_of > historical_limit:
        result.add(
            errors.INVALID_HISTORICAL_DATE,
            f"дата исторического факта {historical_as_of:%d.%m.%Y} позже "
            + (
                f"даты актуальности {as_of_date:%d.%m.%Y}"
                if as_of_date is not None
                else f"конца года загрузки {historical_limit:%d.%m.%Y}"
            ),
            sheet=sheet,
            row=row_no,
            column=template.column("historical_actual_as_of").title,
            raw_value=f"{historical_as_of:%d.%m.%Y}",
        )
        ok = False

    # Маппинг проверяется на дату актуальности файла v2, иначе на конец года загрузки.
    status, _ = references.limit_mapping(article.id, historical_limit)
    if status != MAPPING_CONFIRMED:
        missing = status == MAPPING_MISSING
        result.add(
            errors.LIMIT_MAPPING_MISSING if missing else errors.LIMIT_MAPPING_UNCONFIRMED,
            (
                f"у статьи «{article.name}» нет маппинга на категории на дату актуальности"
                if missing
                else f"маппинг статьи «{article.name}» на категории не подтверждён"
            ),
            sheet=sheet,
            row=row_no,
            column=template.column("article").title,
            raw_value=article.name,
        )
        ok = False

    note = values.get("note")
    if note:
        result.add(
            errors.LIMIT_NOTE_PRESENT,
            "у статьи есть примечание: проверьте его перед применением",
            severity=SEVERITY_WARNING,
            sheet=sheet,
            row=row_no,
            column=template.column("note").title,
            raw_value=note,
        )

    if not ok:
        return None
    return LimitInputRecord(
        row_no=row_no,
        limit_article_id=article.id,
        year=year,
        as_of_date=as_of_date,
        budget_rub=budget,
        # ГГЭ шаблона v2 задаётся на группу — листом «Лимиты ГГЭ» (D115, D117).
        gge_current_limit_rub=None,
        historical_actual_rub=historical,
        historical_actual_as_of=historical_as_of,
        note=note,
    )


def _build_gge_limit(
    values: Mapping[str, Any],
    *,
    row_no: int,
    sheet: spec.SheetSpec,
    references: ReferenceData,
    result: ValidationResult,
) -> GgeLimitInputRecord | None:
    """Лимит ГГЭ группы листа «Лимиты ГГЭ» (D115). Корректировка ничего не пересчитывает."""
    group: ReferenceItem = values["gge_group"]
    limit = values["gge_current_limit"]
    if limit <= 0:
        result.add(
            errors.INVALID_GGE_LIMIT,
            "лимит ГГЭ должен быть больше нуля",
            sheet=sheet.sheet_title,
            row=row_no,
            column=sheet.column("gge_current_limit").title,
            raw_value=limit,
        )
        return None

    adjustment = values.get("adjustment")
    note = values.get("adjustment_note")
    if adjustment is not None and adjustment != 0:
        result.add(
            errors.GGE_ADJUSTMENT,
            f"у группы «{group.name}» есть корректировка лимита ГГЭ: проверьте сумму и комментарий",
            severity=SEVERITY_WARNING,
            sheet=sheet.sheet_title,
            row=row_no,
            column=sheet.column("adjustment").title,
            raw_value=adjustment,
        )
        if not note:
            result.add(
                errors.GGE_ADJUSTMENT_NOTE_MISSING,
                "у корректировки лимита ГГЭ нет комментария: пользователь не увидит её причину",
                severity=SEVERITY_WARNING,
                sheet=sheet.sheet_title,
                row=row_no,
                column=sheet.column("adjustment_note").title,
            )
    return GgeLimitInputRecord(
        row_no=row_no,
        gge_group_id=group.id,
        gge_current_limit_rub=limit,
        adjustment_rub=adjustment,
        adjustment_note=note,
    )


def _build_limit_snapshot(
    values: Mapping[str, Any],
    *,
    row_no: int,
    sheet: str,
    template: spec.TemplateSpec,
    references: ReferenceData,
    result: ValidationResult,
) -> LimitActualSnapshotRecord | None:
    article: ReferenceItem = values["article"]
    year: int = values["year"]
    ok = _check_scope_year(
        year,
        references,
        row_no=row_no,
        sheet=sheet,
        column=template.column("year").title,
        result=result,
    )
    _warn_negative(
        values["actual_year"],
        row_no=row_no,
        sheet=sheet,
        column=template.column("actual_year").title,
        result=result,
    )
    if not ok:
        return None
    return LimitActualSnapshotRecord(
        row_no=row_no,
        limit_article_id=article.id,
        year=values["year"],
        as_of_date=values["as_of_date"],
        actual_year_rub=values["actual_year"],
    )


class _RecordBuilder(Protocol):
    def __call__(
        self,
        values: Mapping[str, Any],
        *,
        row_no: int,
        sheet: str,
        template: spec.TemplateSpec,
        references: ReferenceData,
        result: ValidationResult,
    ) -> ImportRecord | None: ...


_BUILDERS: dict[str, _RecordBuilder] = {
    "FIN_FACT": _build_finance_fact,
    "FIN_PLAN": _build_plan_finance,
    "HEADCOUNT_PLAN": _build_headcount,
    "HEADCOUNT_FACT": _build_headcount,
    "OPENING_BALANCE": _build_opening_balance,
    "LIMITS_INPUT": _build_limit_input,
    "LIMITS_ACTUAL_SNAPSHOT": _build_limit_snapshot,
}


def build_record(
    template: spec.TemplateSpec,
    values: Mapping[str, Any],
    *,
    row_no: int,
    sheet: str,
    references: ReferenceData,
    result: ValidationResult,
    upload_year: int | None = None,
) -> ImportRecord | None:
    """Собирает нормализованную запись строки; `None` — строка отклонена.

    `upload_year` — год, выбранный пользователем при загрузке. Он нужен только лимитам
    (D145), поэтому остальным сборщикам не передаётся: их подпись не меняется.
    """
    if template.dataset_type == LIMITS_INPUT_DATASET:
        return _build_limit_input(
            values,
            row_no=row_no,
            sheet=sheet,
            template=template,
            references=references,
            result=result,
            upload_year=upload_year,
        )
    builder = _BUILDERS[template.dataset_type]
    return builder(
        values,
        row_no=row_no,
        sheet=sheet,
        template=template,
        references=references,
        result=result,
    )


_SHEET_BUILDERS = {
    ("LIMITS_INPUT", spec.GGE_SHEET_KEY): _build_gge_limit,
}


def build_sheet_record(
    template: spec.TemplateSpec,
    sheet: spec.SheetSpec,
    values: Mapping[str, Any],
    *,
    row_no: int,
    references: ReferenceData,
    result: ValidationResult,
) -> ImportRecord | None:
    """Запись строки дополнительного листа; `None` — строка отклонена."""
    builder = _SHEET_BUILDERS[(template.dataset_type, sheet.key)]
    return builder(values, row_no=row_no, sheet=sheet, references=references, result=result)


def check_gge_coverage(
    template: spec.TemplateSpec,
    records: Sequence[ImportRecord],
    *,
    references: ReferenceData,
    result: ValidationResult,
) -> None:
    """Согласованность статей и лимитов ГГЭ в одном файле `LIMITS_INPUT` v2 (D115).

    Предупреждения, а не ошибки: неполная группа не блокирует загрузку, статус ГГЭ такой
    группы будет «нет данных», а не ноль.
    """
    gge_sheet = next(
        (sheet for sheet in template.extra_sheets if sheet.key == spec.GGE_SHEET_KEY), None
    )
    if gge_sheet is None:
        return
    articles = [record for record in records if isinstance(record, LimitInputRecord)]
    limits = [record for record in records if isinstance(record, GgeLimitInputRecord)]
    groups_of_articles: set[int] = set()
    for record in articles:
        article = references.limit_articles.by_id(record.limit_article_id)
        if article is not None and article.gge_group_id is not None:
            groups_of_articles.add(article.gge_group_id)
    groups_with_limit = {record.gge_group_id for record in limits}

    for group_id in sorted(groups_of_articles - groups_with_limit):
        group = references.gge_groups.by_id(group_id)
        name = group.name if group is not None else str(group_id)
        result.add(
            errors.GGE_LIMIT_MISSING,
            f"для группы ГГЭ «{name}» в файле есть статьи, но нет лимита ГГЭ",
            severity=SEVERITY_WARNING,
            sheet=gge_sheet.sheet_title,
            raw_value=name,
        )
    for limit in limits:
        if limit.gge_group_id in groups_of_articles:
            continue
        group = references.gge_groups.by_id(limit.gge_group_id)
        name = group.name if group is not None else str(limit.gge_group_id)
        result.add(
            errors.GGE_GROUP_WITHOUT_ARTICLES,
            f"в файле нет ни одной статьи группы ГГЭ «{name}»",
            severity=SEVERITY_WARNING,
            sheet=gge_sheet.sheet_title,
            row=limit.row_no,
        )


def check_duplicates(
    template: spec.TemplateSpec | spec.SheetSpec,
    records: Sequence[ImportRecord],
    *,
    sheet: str,
    result: ValidationResult,
) -> None:
    """Проверяет дубликаты по ключу набора данных. Строки не удаляются."""
    seen: dict[tuple[Any, ...], int] = {}
    for record in records:
        key = tuple(getattr(record, field) for field in template.duplicate_key)
        first_row = seen.get(key)
        if first_row is None:
            seen[key] = record.row_no
            continue
        result.add(
            errors.DUPLICATE_ROW,
            f"строка повторяет строку {first_row} по ключу набора данных",
            severity=template.duplicate_severity,
            sheet=sheet,
            row=record.row_no,
        )


LIMITS_INPUT_DATASET: Final = "LIMITS_INPUT"
#: Версия шаблона лимитов, начиная с которой год задаёт пользователь, а не файл (D145).
LIMITS_EXPLICIT_YEAR_VERSION: Final = 3


def check_upload_year(
    template: spec.TemplateSpec,
    template_version: int | None,
    upload_year: int | None,
    result: ValidationResult,
) -> bool:
    """Год загрузки лимитов обязателен для шаблона без «Даты актуальности» (D145).

    Без года неизвестно, какой год загрузка замещает: принять такой файл — значит угадать
    период активной версии. Поэтому файл отклоняется целиком, а не построчно.
    """
    if template.dataset_type != LIMITS_INPUT_DATASET or upload_year is not None:
        return True
    version = template.version if template_version is None else template_version
    if version < LIMITS_EXPLICIT_YEAR_VERSION:
        return True
    result.add(
        errors.LIMITS_YEAR_REQUIRED,
        f"в шаблоне лимитов версии {version} нет «Даты актуальности»: год загрузки "
        "выбирается при загрузке файла",
        sheet=template.sheet_title,
    )
    return False


def check_deprecated_as_of_date(
    template: spec.TemplateSpec,
    template_version: int | None,
    *,
    result: ValidationResult,
) -> None:
    """Файл прежней версии принят, но его «Дата актуальности» больше не источник истины.

    Молчаливо игнорировать колонку нельзя: экономист должен знать, что год загрузки задан
    отдельно, а дата актуальности в BI — параметр представления (D145, D147).
    """
    if template.dataset_type != LIMITS_INPUT_DATASET or template_version is None:
        return
    if template_version >= LIMITS_EXPLICIT_YEAR_VERSION:
        return
    result.add(
        errors.LIMITS_AS_OF_DATE_DEPRECATED,
        "колонка «Дата актуальности» устарела: год загрузки задаётся при загрузке файла, "
        "а дата актуальности в BI выбирается в разделе лимитов",
        severity=SEVERITY_WARNING,
        sheet=template.sheet_title,
    )


def check_single_as_of_date(
    template: spec.TemplateSpec,
    records: Sequence[ImportRecord],
    *,
    sheet: str,
    result: ValidationResult,
) -> None:
    """В одном файле лимитов «Дата актуальности» должна быть единственной (D30)."""
    field = template.as_of_date_field
    if field is None or not records:
        return
    reference = getattr(records[0], field)
    for record in records[1:]:
        value = getattr(record, field)
        if value == reference:
            continue
        result.add(
            errors.MIXED_AS_OF_DATE,
            f"в файле несколько дат актуальности: {value:%d.%m.%Y} и "
            f"{reference:%d.%m.%Y} (строка {records[0].row_no})",
            sheet=sheet,
            row=record.row_no,
            raw_value=f"{value:%d.%m.%Y}",
        )


def check_plan_levels(
    template: spec.TemplateSpec,
    records: Sequence[ImportRecord],
    *,
    sheet: str,
    result: ValidationResult,
) -> None:
    """В одной группе и периоде план задаётся либо по группе, либо по категориям (D9)."""
    if template.dataset_type != "FIN_PLAN":
        return
    group_level: dict[tuple[int, int], int] = {}
    category_level: dict[tuple[int, int], int] = {}
    for record in records:
        if not isinstance(record, PlanFinanceRecord):
            continue
        key = (record.period_id, record.group_id)
        target = group_level if record.category_id is None else category_level
        target.setdefault(key, record.row_no)
    for key, row_no in sorted(group_level.items(), key=lambda item: item[1]):
        other = category_level.get(key)
        if other is None:
            continue
        result.add(
            errors.PLAN_LEVEL_CONFLICT,
            f"в этом периоде и группе есть и план уровня группы, и план по категориям "
            f"(строка {other})",
            sheet=sheet,
            row=row_no,
        )
