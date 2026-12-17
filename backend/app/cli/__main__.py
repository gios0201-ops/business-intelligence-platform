# Modified for the Nova BI demo edition. See NOTICE.
"""Точка входа CLI: `python -m app.cli <команда>`.

Команды:

    import-file     загрузить файл шаблона (по умолчанию сразу применить данные)
    rollback-import откатить последнюю применённую загрузку
    close-period    закрыть период набора факта (причина обязательна)
    reopen-period   переоткрыть закрытый период (причина обязательна)
    show-import     показать сводку по загрузке
    show-calculations  сверка слоя расчётов на активных данных года (только чтение)
    auth-create-user   завести пользователя для входа по коду и/или выдать ему роль
    storage-audit      классифицировать файлы хранилища загрузок (только чтение)
    storage-cleanup    удалить осиротевшие и временные файлы (по умолчанию сухой прогон)

Набор данных определяется листом `_META` загруженного файла. Аргумент `--dataset`
является проверкой ожидания и не может переопределить метаданные книги.
"""

import argparse
import logging
import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Final

from app.core.config import get_settings
from app.core.database import get_engine
from app.models.imports import DATASET_TYPES, PERIOD_STATUS_DATASETS
from app.services.auth.errors import ProvisioningError
from app.services.auth.provisioning import ASSIGNABLE_ROLES, provision_user
from app.services.calculations.cashflow import cashflow_from_context
from app.services.calculations.context import build_calculation_context, snapshot_connection
from app.services.calculations.errors import CalculationError
from app.services.calculations.finance import finance_summary_from_context
from app.services.calculations.headcount import headcount_from_context
from app.services.calculations.top_expenses import top_expenses_from_context
from app.services.imports.application import backfill
from app.services.imports.application.import_service import (
    ApplyNotAllowedError,
    ImportOutcome,
    ImportRejected,
    ImportService,
    PlanVersionRequest,
    build_service,
)
from app.services.imports.application.periods import PeriodStatusError
from app.services.imports.application.rollback import RollbackError
from app.services.imports.application.storage import LocalFileStorage
from app.services.imports.application.storage_audit import (
    CATEGORIES,
    DEFAULT_GRACE_HOURS,
    StorageAudit,
    audit_storage,
    cleanup_storage,
)
from app.services.imports.validation import ValidationIssue

EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
EXIT_USAGE: Final = 2
MAX_PRINTED_ISSUES: Final = 20


def _period_id(value: str) -> int:
    """Период в виде `ГГГГММ`, `ГГГГ-ММ` или `ММ.ГГГГ`."""
    text = value.strip()
    if text.isdigit() and len(text) == 6:
        year, month = int(text[:4]), int(text[4:])
    elif "-" in text:
        year_part, month_part = text.split("-", 1)
        year, month = int(year_part), int(month_part)
    elif "." in text:
        month_part, year_part = text.split(".", 1)
        year, month = int(year_part), int(month_part)
    else:
        raise argparse.ArgumentTypeError("ожидается период в формате ГГГГММ, ГГГГ-ММ или ММ.ГГГГ")
    if not 1 <= month <= 12 or not 2000 <= year <= 2100:
        raise argparse.ArgumentTypeError("период вне допустимого диапазона")
    return year * 100 + month


MAX_ARCHIVE_ENTRIES_LIMIT: Final = 65536


def _format_period(period_id: int) -> str:
    return f"{period_id // 100}-{period_id % 100:02d}"


def _print_issues(issues: tuple[ValidationIssue, ...] | list[ValidationIssue]) -> None:
    shown = list(issues)[:MAX_PRINTED_ISSUES]
    for issue in shown:
        location = issue.location or "файл"
        print(f"  [{issue.severity}] {issue.code} — {location}: {issue.message}")
    remaining = len(issues) - len(shown)
    if remaining > 0:
        print(f"  … ещё {remaining} замечаний, полный список — в import_error")


def _print_outcome(outcome: ImportOutcome) -> None:
    periods = ", ".join(_format_period(period) for period in outcome.covered_periods)
    print(f"Загрузка #{outcome.batch_id}: {outcome.dataset_type}, версия {outcome.version_no}")
    print(f"  статус:      {outcome.status}")
    print(f"  единица:     {outcome.unit}")
    print(f"  периоды:     {periods}")
    print(
        "  строки:      всего {total}, принято {valid}, отклонено {rejected}, "
        "пустых пропущено {ignored_empty}".format(**outcome.rows)
    )
    print(f"  SHA256:      {outcome.file_sha256}")
    print(f"  файл:        {outcome.storage_key}")
    if outcome.plan_version_id is not None:
        print(f"  версия плана: {outcome.plan_version_id}")
    if outcome.plan_version_activated:
        print("  версия плана активна для года")
    if outcome.duplicate_of:
        ids = ", ".join(str(item) for item in outcome.duplicate_of)
        print(f"  ВНИМАНИЕ:    файл с таким SHA256 уже загружался (загрузки {ids})")
    if outcome.superseded_batches:
        ids = ", ".join(str(item) for item in outcome.superseded_batches)
        print(f"  заменены:    {ids}")
    if outcome.opened_periods:
        opened = ", ".join(_format_period(period) for period in outcome.opened_periods)
        print(f"  открыты:     {opened}")
    if outcome.validation.issues:
        print("  замечания:")
        _print_issues(outcome.validation.issues)


def _command_import(service: ImportService, args: argparse.Namespace) -> int:
    plan_version = None
    if args.plan_version_code or args.plan_version:
        if not (args.plan_version_code and args.plan_version):
            print("Ошибка: для версии плана нужны и --plan-version-code, и --plan-version.")
            return EXIT_USAGE
        plan_version = PlanVersionRequest(
            code=args.plan_version_code,
            name=args.plan_version,
            activate=args.activate_plan_version,
        )
    try:
        outcome = service.import_file(
            Path(args.file),
            expected_dataset_type=args.dataset,
            plan_version=plan_version,
            limits_year=args.year,
            actor_email=args.actor_email,
            apply=not args.no_apply,
            comment=args.comment,
        )
    except ImportRejected as exc:
        print("Файл отклонён: загрузка не создана, данные не изменены.")
        _print_issues(exc.issues)
        return EXIT_FAILED
    except ApplyNotAllowedError as exc:
        # Файл проверен и сохранён, но применение запрещено инвариантом (D81).
        print(f"Применение запрещено: {exc}.")
        print(f"Загрузка #{exc.batch_id} сохранена со статусом VALIDATED. Данные НЕ применены.")
        return EXIT_FAILED
    except LookupError as exc:
        print(f"Ошибка: {exc}")
        return EXIT_USAGE

    _print_outcome(outcome)
    if outcome.applied:
        print("Данные применены.")
        return EXIT_OK
    print("Данные НЕ применены.")
    return EXIT_FAILED


def _command_rollback(service: ImportService, args: argparse.Namespace) -> int:
    try:
        result = service.rollback_import(
            args.batch_id, reason=args.reason, actor_email=args.actor_email
        )
    except (RollbackError, PeriodStatusError, LookupError) as exc:
        print(f"Откат не выполнен: {exc}")
        return EXIT_FAILED
    print(f"Загрузка #{result.batch_id} откачена ({result.dataset_type}).")
    for period_id, restored in sorted(result.restored.items()):
        target = f"загрузка #{restored}" if restored is not None else "активной версии нет"
        print(f"  {_format_period(period_id)} → {target}")
    if result.cleared_periods:
        cleared = ", ".join(_format_period(period) for period in result.cleared_periods)
        print(f"  переведены в NO_DATA: {cleared}")
    return EXIT_OK


def _command_period(service: ImportService, args: argparse.Namespace, *, close: bool) -> int:
    action = service.close_period if close else service.reopen_period
    try:
        status = action(args.dataset, args.period, reason=args.reason, actor_email=args.actor_email)
    except (PeriodStatusError, LookupError) as exc:
        print(f"Статус периода не изменён: {exc}")
        return EXIT_FAILED
    print(f"{args.dataset} {_format_period(args.period)} → {status}")
    return EXIT_OK


def _command_show(service: ImportService, args: argparse.Namespace) -> int:
    try:
        summary = service.describe_import(args.batch_id)
    except LookupError as exc:
        print(f"Ошибка: {exc}")
        return EXIT_FAILED
    batch = summary["batch"]
    assert isinstance(batch, dict)
    for key, value in batch.items():
        print(f"  {key}: {value}")
    active = summary["active_periods"]
    assert isinstance(active, list)
    if active:
        periods = ", ".join(_format_period(period) for period in active)
        print(f"  активна в периодах: {periods}")
    issues = summary["issues"]
    assert isinstance(issues, list)
    if issues:
        print("  замечания:")
        for issue in issues:
            print(
                f"    [{issue['severity']}] {issue['error_code']} — "
                f"строка {issue['row_no']}: {issue['message']}"
            )
    return EXIT_OK


def _command_backfill_actualization(args: argparse.Namespace) -> int:
    """Восстановление дат актуализации по журналу версий (D161).

    Без `--apply` — сухой прогон: печатается план «месяц → дата → загрузка» и ничего не
    меняется. С `--apply` записываются только `period_actualization` и `audit_log`.
    """
    engine = get_engine()
    with engine.connect() as connection:
        plan = backfill.plan_backfill(connection)

    print(f"Месяцев в журнале применений: {len(plan.rows)}")
    for row in plan.rows:
        mark = "меняется" if row.changes else "без изменений"
        current = row.current_date.isoformat() if row.current_date else "нет"
        print(
            f"  {row.period_id}: {current} → {row.derived_date.isoformat()} "
            f"(загрузка {row.batch_id}, {row.dataset_type}) — {mark}"
        )
    print(f"К изменению: {len(plan.changing)}")

    if not plan.deterministic:
        print(
            "Восстановление неоднозначно: нет применений для месяцев "
            + ", ".join(str(period) for period in plan.ambiguous)
        )
        print("Даты не изменены — нужно решение человека.")
        return EXIT_FAILED

    if not args.apply:
        print("Сухой прогон: ничего не изменено. Повторите с --apply, чтобы записать.")
        return EXIT_OK

    with engine.begin() as connection:
        # План считается заново в той же транзакции: между прогонами мог прийти новый apply.
        fresh = backfill.plan_backfill(connection)
        if not fresh.deterministic:
            print("Состояние изменилось между прогонами: восстановление отменено.")
            return EXIT_FAILED
        updated = backfill.apply_backfill(connection, fresh)
    print(f"Проставлено месяцев: {len(updated)}")
    return EXIT_OK


def _command_show_calculations(args: argparse.Namespace) -> int:
    """Диагностическая сверка слоя расчётов на активных данных. Только чтение."""
    million = Decimal("1000000")

    def mln(value: Decimal | None) -> str:
        return "—" if value is None else str((value / million).quantize(Decimal("0.001")))

    with snapshot_connection(get_engine()) as connection:
        # Один контекст на запуск: все блоки считаются по одному снимку данных (D47).
        try:
            context = build_calculation_context(connection, year=args.year)
        except CalculationError as exc:
            print(f"Расчёт невозможен: {exc}")
            return EXIT_FAILED
        summary = finance_summary_from_context(context, month=args.month)
        flow = cashflow_from_context(context, month=args.month)
        people = headcount_from_context(context, month=args.month)
        top = top_expenses_from_context(context, month=args.month)

        meta = summary.metadata
        mode = "месяц" if args.month else "год (YTD)"
        print(f"Режим: {mode}; год {meta.year}")
        print(
            f"  последний закрытый период: {meta.last_closed_period}; "
            f"предварительные данные: {'да' if meta.preliminary else 'нет'}; "
            f"версия плана: {meta.plan_version_code}"
        )
        print(f"  лимиты доступны: {meta.limits_available} ({meta.limits_reason or '—'})")
        print("  группы (млн ₽): факт / план / прогресс")
        for group in summary.groups:
            print(
                f"    {group.code}: {mln(group.metrics.fact)} / {mln(group.metrics.plan)} / "
                f"{group.metrics.progress_pct}"
            )
        print(f"  расходы: {mln(summary.total_expenses.fact)}")
        print(f"  доходы:  {mln(summary.total_income.fact)}")
        print("  полный годовой план:")
        for group in summary.full_year_plan:
            print(f"    {group.code}: {mln(group.metrics.plan)}")
        print(
            f"  остаток: начало {mln(flow.opening_balance)}, конец {mln(flow.closing_balance)}, "
            f"подтверждён: {flow.opening_balance_confirmed}"
        )
        print(f"  средняя численность по закрытым месяцам: {people.average_actual}")
        print(f"  Top-{top.limit}:")
        for item in top.items[:MAX_PRINTED_ISSUES]:
            print(f"    {item.rank}. {item.category_code}: {mln(item.amount)} ({item.share_pct}%)")
    return EXIT_OK


def _command_auth_create_user(args: argparse.Namespace) -> int:
    """Заведение пользователя (D60). Код входа не отправляется, пароль не создаётся."""
    try:
        result = provision_user(
            get_engine(),
            get_settings(),
            email=args.email,
            role=args.role,
            full_name=args.full_name,
        )
    except ProvisioningError as exc:
        print(f"Пользователь не заведён: {exc}")
        return EXIT_FAILED
    user_state = "создан" if result.user_created else "уже существует"
    role_state = "выдана" if result.role_granted else "уже была"
    print(f"Пользователь {user_state}; роль {args.role} {role_state}.")
    print(f"  роли: {', '.join(result.roles)}")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli", description="Административные операции Nova BI"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_actor(target: argparse.ArgumentParser) -> None:
        target.add_argument(
            "--actor-email",
            help="email существующего активного пользователя; пользователь не создаётся",
        )

    importer = subparsers.add_parser("import-file", help="загрузить файл шаблона")
    importer.add_argument("--file", required=True, help="путь к файлу .xlsx")
    importer.add_argument(
        "--dataset",
        choices=sorted(DATASET_TYPES),
        help="ожидаемый набор данных; должен совпасть с листом _META",
    )
    importer.add_argument(
        "--plan-version-code",
        help="технический код версии плана, например LEGACY_2026_V1 (только FIN_PLAN)",
    )
    importer.add_argument("--plan-version", help="название версии плана (только FIN_PLAN)")
    importer.add_argument(
        "--activate-plan-version",
        action="store_true",
        help="после успешного применения сделать версию плана активной для года",
    )
    importer.add_argument(
        "--year",
        type=int,
        help="год загрузки лимитов: задаётся явно, из файла не выводится (только LIMITS_INPUT)",
    )
    importer.add_argument(
        "--no-apply", action="store_true", help="только проверить файл, данные не применять"
    )
    importer.add_argument("--comment", help="комментарий к загрузке")
    add_actor(importer)

    rollback_parser = subparsers.add_parser(
        "rollback-import", help="откатить последнюю применённую загрузку"
    )
    rollback_parser.add_argument("--batch-id", required=True, type=int)
    rollback_parser.add_argument("--reason", required=True, help="причина отката")
    add_actor(rollback_parser)

    for name, help_text in (
        ("close-period", "закрыть период набора факта"),
        ("reopen-period", "переоткрыть закрытый период"),
    ):
        period_parser = subparsers.add_parser(name, help=help_text)
        period_parser.add_argument(
            "--dataset", required=True, choices=sorted(PERIOD_STATUS_DATASETS)
        )
        period_parser.add_argument("--period", required=True, type=_period_id)
        period_parser.add_argument("--reason", required=True, help="причина изменения статуса")
        add_actor(period_parser)

    show = subparsers.add_parser("show-import", help="сводка по загрузке")
    show.add_argument("--batch-id", required=True, type=int)


    calculations = subparsers.add_parser(
        "show-calculations", help="сверка слоя расчётов на активных данных года"
    )
    calculations.add_argument("--year", required=True, type=int)
    calculations.add_argument("--month", type=int, help="месяц; без него — режим года (YTD)")

    subparsers.add_parser(
        "storage-audit", help="классифицировать файлы хранилища загрузок (только чтение)"
    )

    backfill = subparsers.add_parser(
        "backfill-actualization",
        help=(
            "восстановить даты актуализации по журналу версий "
            "(по умолчанию сухой прогон, ничего не меняет)"
        ),
    )
    backfill.add_argument(
        "--apply",
        action="store_true",
        help="действительно записать даты; без флага печатается только план",
    )

    cleanup = subparsers.add_parser(
        "storage-cleanup",
        help="удалить осиротевшие и временные файлы хранилища (по умолчанию сухой прогон)",
    )
    cleanup.add_argument(
        "--delete",
        action="store_true",
        help="действительно удалять; без флага выполняется только сухой прогон",
    )
    cleanup.add_argument(
        "--grace-hours",
        type=int,
        default=DEFAULT_GRACE_HOURS,
        help=(
            "не трогать файлы моложе указанного возраста, часов "
            f"(по умолчанию {DEFAULT_GRACE_HOURS})"
        ),
    )

    create_user = subparsers.add_parser(
        "auth-create-user",
        help="завести пользователя для входа по коду и/или выдать роль (без пароля и письма)",
    )
    create_user.add_argument(
        "--email", required=True, help="email из разрешённого домена (AUTH_ALLOWED_DOMAINS)"
    )
    create_user.add_argument("--role", required=True, choices=ASSIGNABLE_ROLES)
    create_user.add_argument("--full-name", help="имя для отображения; только при создании")

    return parser


def _storage_audit() -> tuple[StorageAudit, LocalFileStorage]:
    """Общая подготовка команд хранилища: снимок и само хранилище."""
    settings = get_settings()
    file_storage = LocalFileStorage(settings.import_storage_dir)
    with get_engine().connect() as connection:
        return audit_storage(connection, file_storage), file_storage


def _command_storage_audit() -> int:
    audit, _ = _storage_audit()
    counts = audit.counts()
    sizes = audit.sizes()
    print(f"хранилище: {audit.storage_root}")
    print(f"батчей со ссылкой на файл: {audit.batches_with_reference}")
    for category in CATEGORIES:
        print(f"  {category}: {counts[category]} файлов, {sizes[category]} байт")
    for item in audit.by_category("orphan") + audit.by_category("staging"):
        print(f"  кандидат на уборку: {item.key} ({item.category}, {item.size_bytes} байт)")
    for item in audit.by_category("unknown"):
        print(f"  неизвестный объект (никогда не удаляется автоматически): {item.key}")
    for key in audit.missing_references:
        print(f"  ОШИБКА: в БД есть ссылка, файла нет: {key}")
    return EXIT_FAILED if audit.missing_references else EXIT_OK


def _command_storage_cleanup(args: argparse.Namespace) -> int:
    if args.grace_hours < 0:
        print("--grace-hours не может быть отрицательным", file=sys.stderr)
        return EXIT_USAGE
    audit, file_storage = _storage_audit()
    result = cleanup_storage(
        audit,
        file_storage,
        delete=args.delete,
        grace=timedelta(hours=args.grace_hours),
    )
    mode = "удаление" if args.delete else "сухой прогон"
    print(f"уборка хранилища ({mode}), отсрочка {args.grace_hours} ч")
    for item in result.candidates:
        print(f"  кандидат: {item.key} ({item.category}, {item.size_bytes} байт)")
    for item in result.kept_recent:
        print(f"  оставлен как свежий: {item.key} ({item.category})")
    for key in result.skipped_unsafe:
        print(f"  пропущен как небезопасный путь: {key}")
    for key in result.deleted:
        print(f"  удалён: {key}")
    for directory in result.removed_directories:
        print(f"  удалён пустой каталог: {directory}")
    for key in audit.missing_references:
        print(f"  ОШИБКА: в БД есть ссылка, файла нет: {key}")
    for item in audit.by_category("unknown"):
        print(f"  неизвестный объект (не удаляется): {item.key}")
    if args.delete:
        print(f"удалено файлов: {len(result.deleted)}, освобождено байт: {result.deleted_bytes}")
    else:
        print(f"кандидатов к удалению: {len(result.candidates)}; удаление не выполнялось")
    return EXIT_FAILED if audit.missing_references else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    if args.command == "auth-create-user":
        return _command_auth_create_user(args)
    if args.command == "storage-audit":
        return _command_storage_audit()
    if args.command == "storage-cleanup":
        return _command_storage_cleanup(args)
    service = build_service()

    match args.command:
        case "import-file":
            return _command_import(service, args)
        case "rollback-import":
            return _command_rollback(service, args)
        case "close-period":
            return _command_period(service, args, close=True)
        case "reopen-period":
            return _command_period(service, args, close=False)
        case "show-import":
            return _command_show(service, args)
        case "show-calculations":
            return _command_show_calculations(args)
        case "backfill-actualization":
            return _command_backfill_actualization(args)
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
