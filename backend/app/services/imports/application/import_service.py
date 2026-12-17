# Modified for the Nova BI demo edition. See NOTICE.
"""Сервис импорта: приём файла, проверка, сохранение и применение данных.

Порядок работы и его причины:

1. проверка размера и структуры архива — до openpyxl;
2. SHA256 по исходным байтам;
3. разбор и валидация (этап 4A) — без записи в БД;
4. определение scope периодов по нормализованным строкам;
5. сохранение файла в хранилище (staging → итоговый ключ);
6. транзакция метаданных: `import_batch` + `import_error` + статус;
7. отдельная транзакция применения: бизнес-строки, активные версии, статусы периодов.

Батч создаётся после разбора, потому что `import_batch.period_from/period_to/year/
version_no` объявлены NOT NULL: scope известен только из строк. Файл, из которого не
удалось определить ни одного периода, отклоняется без записи в БД и без сохранения.

Атомарность. Полностью атомарной операции между PostgreSQL и файловой системой здесь нет,
и она не заявляется. Инвариант, который гарантируется: **частично применённых бизнес-строк
не существует** — вставка строк, переключение активных версий и статусы периодов идут в
одной транзакции. Возможные окна несогласованности описаны в `import-workflow-v1.md`.
"""

import hashlib
import json
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from sqlalchemy import Connection, Engine, text

from app.core.config import Settings, get_settings
from app.core.database import get_engine
from app.services.auth.service import utc_now
from app.services.imports import errors
from app.services.imports.application import (
    activation,
    cancellation,
    error_report,
    file_removal,
    lifecycle,
    periods,
    rollback,
    safety,
    scope,
    storage,
    summary,
    versioning,
)
from app.services.imports.application import (
    apply as apply_module,
)
from app.services.imports.references import load_reference_data
from app.services.imports.templates import spec
from app.services.imports.templates.parser import ParseResult, parse_workbook
from app.services.imports.templates.reader import WorkbookReadError
from app.services.imports.validation import (
    SEVERITY_WARNING,
    ValidationIssue,
    ValidationResult,
)
from app.services.plans import activation as plan_activation

logger = logging.getLogger(__name__)

SOURCE_SYSTEM_EXCEL: Final = "EXCEL"

# Текст замечания при технической ошибке применения. Он сохраняется в `import_error` и
# показывается администратору, поэтому не содержит подробностей исключения: у ошибки БД
# внутри могут быть SQL, имя ограничения и значения параметров. Причина — в журнале.
APPLY_FAILED_MESSAGE: Final = (
    "применение прервано технической ошибкой: данные не изменены, "
    "загрузка отменена — обратитесь к администратору системы"
)

# Наборы, которые можно загрузить и проверить, но нельзя применить НИКАКИМ штатным путём
# (Admin API, интерфейс, CLI, прямой вызов сервиса) (D34, D39, D81). Проверка —
# `ensure_apply_allowed` в `_apply_batch`, через который проходит любое применение.
# `LIMITS_INPUT` v2 применяется с фазы 2.3B (D117): дата актуальности вводится значением,
# методика подтверждена. Снимок факта лимитов источником расчёта не становится (D114).
APPLY_PENDING_CONFIRMATION: Final = frozenset({"LIMITS_ACTUAL_SNAPSHOT"})
# Наборы, которые применяются только из шаблона Excel (`source_system = EXCEL`). Исторические
# батчи legacy-книги по лимитам (ГГЭ на статью, дата актуальности — формула `TODAY()`) не
# становятся активными ни одним путём, в том числе через `import_records` (D39, D117).
APPLY_TEMPLATE_ONLY: Final = frozenset({"LIMITS_INPUT"})

# Повторная загрузка того же файла (SHA256) через Admin API запрещена, пока существующая
# загрузка ждёт применения или применена (D79). После отказа, отмены, отката или вытеснения
# файл можно загрузить снова — с существующим предупреждением DUPLICATE_FILE.
DUPLICATE_BLOCKING_STATUSES: Final = frozenset(
    {lifecycle.UPLOADED, lifecycle.VALIDATING, lifecycle.VALIDATED, lifecycle.APPLIED}
)
_DUPLICATE_LOCK_NAMESPACE: Final = "nova_bi.import.sha256"


class ImportRejected(RuntimeError):
    """Файл отклонён до создания батча: в БД и хранилище ничего не осталось."""

    def __init__(self, issues: Sequence[ValidationIssue]) -> None:
        super().__init__("файл отклонён")
        self.issues = tuple(issues)


class DuplicateImportError(RuntimeError):
    """Такой же файл уже ждёт применения или применён: новый батч не создан."""

    def __init__(self, batch_id: int) -> None:
        super().__init__(f"такой файл уже загружен: загрузка {batch_id}")
        self.batch_id = batch_id


class BatchNotFoundError(LookupError):
    def __init__(self, batch_id: int) -> None:
        super().__init__(f"загрузка {batch_id} не найдена")
        self.batch_id = batch_id


class BatchNotApplicableError(RuntimeError):
    """Батч не в статусе VALIDATED: уже применён, отменён, откачен или не прошёл проверку."""

    def __init__(self, batch_id: int, status: str) -> None:
        super().__init__(f"загрузка {batch_id} в статусе {status} не может быть применена")
        self.batch_id = batch_id
        self.status = status


class ApplyNotAllowedError(RuntimeError):
    """Применение запрещено политикой: набор ждёт подтверждения или источник не шаблон.

    Батч при этом не отменяется и не удаляется: проверенная загрузка остаётся `VALIDATED`.
    """

    PENDING_CONFIRMATION: Final = "PENDING_BUSINESS_CONFIRMATION"
    UNSUPPORTED_SOURCE: Final = "UNSUPPORTED_SOURCE"

    def __init__(self, batch_id: int, reason: str, *, dataset_type: str | None = None) -> None:
        if reason == self.PENDING_CONFIRMATION:
            message = (
                f"набор {dataset_type} не применяется: факт лимитов считается из финансового "
                f"факта (D114); загрузка {batch_id} проверена и остаётся без применения"
            )
        elif reason == self.UNSUPPORTED_SOURCE and dataset_type is not None:
            message = (
                f"набор {dataset_type} применяется только из шаблона Excel; загрузка "
                f"{batch_id} из другого источника остаётся без применения"
            )
        else:
            message = f"загрузку {batch_id} нельзя применить: {reason}"
        super().__init__(message)
        self.batch_id = batch_id
        self.reason = reason
        self.dataset_type = dataset_type


def ensure_apply_allowed(
    dataset_type: str, batch_id: int, source_system: str = SOURCE_SYSTEM_EXCEL
) -> None:
    """Инвариант D81: снимок факта лимитов не применяется (D114); входные значения лимитов —
    только из шаблона Excel v2 (D117).

    Вызывается в начале каждого применения, до транзакции: отказ не меняет статус батча.
    """
    if dataset_type in APPLY_PENDING_CONFIRMATION:
        raise ApplyNotAllowedError(
            batch_id, ApplyNotAllowedError.PENDING_CONFIRMATION, dataset_type=dataset_type
        )
    if dataset_type in APPLY_TEMPLATE_ONLY and source_system != SOURCE_SYSTEM_EXCEL:
        raise ApplyNotAllowedError(
            batch_id, ApplyNotAllowedError.UNSUPPORTED_SOURCE, dataset_type=dataset_type
        )


class StoredFileMismatchError(RuntimeError):
    """Сохранённый файл отсутствует или не совпадает с проверенным (SHA256, scope, строки)."""


class BatchHasErrorsError(RuntimeError):
    """У загрузки есть ошибки валидации: при загрузке или при повторной проверке.

    `revalidation = True` — ошибки нашла повторная проверка перед применением: батч отменён
    (`CANCELLED`), новые замечания сохранены в `import_error`.
    """

    def __init__(self, batch_id: int, *, revalidation: bool = False) -> None:
        super().__init__(f"у загрузки {batch_id} есть ошибки валидации")
        self.batch_id = batch_id
        self.revalidation = revalidation


@dataclass(frozen=True, slots=True)
class PlanVersionRequest:
    """Версия плана для набора FIN_PLAN: выбирается явно, не по имени файла.

    `code` — стабильный технический идентификатор, по которому версия и находится;
    `name` — человекочитаемое название (D33). `activate` (CLI `--activate-plan-version`)
    активирует версию только после успешного применения данных, через общую доменную
    активацию (D86): регистрация батча статус версии не меняет.
    """

    code: str
    name: str
    activate: bool = False


@dataclass(slots=True)
class ImportOutcome:
    """Итог загрузки для CLI и Admin API."""

    dataset_type: str
    batch_id: int
    status: str
    validation: ValidationResult
    storage_key: str
    file_sha256: str
    covered_periods: tuple[int, ...]
    version_no: int
    unit: str | None = None
    plan_version_id: int | None = None
    applied: bool = False
    opened_periods: tuple[int, ...] = ()
    superseded_batches: tuple[int, ...] = ()
    plan_version_activated: bool = False
    duplicate_of: tuple[int, ...] = ()
    rows: dict[str, int] = field(default_factory=dict)
    source_system: str = SOURCE_SYSTEM_EXCEL


class ActualizationPeriodsError(ValueError):
    """Выбранные месяцы не подходят для актуализации этой загрузкой (D150)."""

    def __init__(self, batch_id: int, reason: str, periods: Sequence[int] = ()) -> None:
        super().__init__(f"загрузка {batch_id}: {reason}")
        self.batch_id = batch_id
        self.reason = reason
        self.periods = tuple(periods)


def _selected_or_all(outcome: "ImportOutcome", selected: Sequence[int] | None) -> tuple[int, ...]:
    """Месяцы, в которых загрузка станет активной версией (D150).

    Выбор обязан быть непустым подмножеством области файла: месяц, которого в файле нет,
    нечем актуализировать. Наборы без месячной детализации (годовые) актуализируются
    целиком — выбирать в них нечего.
    """
    covered = tuple(outcome.covered_periods)
    if selected is None:
        return covered
    chosen = tuple(sorted(set(selected)))
    if not chosen:
        raise ActualizationPeriodsError(outcome.batch_id, "не выбрано ни одного месяца")
    if outcome.dataset_type not in activation.PARTIAL_PERIOD_DATASETS:
        if set(chosen) != set(covered):
            raise ActualizationPeriodsError(
                outcome.batch_id, "набор данных актуализируется целиком", chosen
            )
        return covered
    outside = tuple(period for period in chosen if period not in set(covered))
    if outside:
        raise ActualizationPeriodsError(
            outcome.batch_id, "выбранные месяцы отсутствуют в файле", outside
        )
    return chosen


def _sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _audit(
    connection: Connection,
    *,
    action: str,
    entity: str,
    entity_id: str,
    user_id: int | None,
    payload: dict[str, object],
) -> None:
    connection.execute(
        text(
            "INSERT INTO audit_log (user_id, action, entity, entity_id, payload) "
            "VALUES (:user_id, :action, :entity, :entity_id, CAST(:payload AS jsonb))"
        ),
        {
            "user_id": user_id,
            "action": action,
            "entity": entity,
            "entity_id": entity_id,
            "payload": json.dumps(payload, ensure_ascii=False),
        },
    )


class ImportService:
    """Прикладной сервис импорта. Не зависит от HTTP: его вызывают CLI и Admin API (этап 11)."""

    def __init__(
        self,
        engine: Engine,
        file_storage: storage.FileStorage,
        limits: safety.SafetyLimits,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._engine = engine
        self._storage = file_storage
        self._limits = limits
        #: Серверное время: им датируется актуализация месяца при применении (D156).
        self._clock = clock

    # --- вспомогательные операции -------------------------------------------------

    def _read_payload(self, path: Path) -> bytes:
        size = path.stat().st_size
        if size > self._limits.max_file_size_bytes:
            limit_mb = self._limits.max_file_size_bytes // (1024 * 1024)
            raise WorkbookReadError(errors.FILE_TOO_LARGE, f"файл больше {limit_mb} МБ")
        return path.read_bytes()

    def resolve_actor(self, connection: Connection, email: str | None) -> int | None:
        """Пользователь-инициатор. Пользователи автоматически не создаются."""
        if not email:
            return None
        user_id = connection.execute(
            text("SELECT user_id FROM app_user WHERE email = :email AND is_active"),
            {"email": email.strip().lower()},
        ).scalar_one_or_none()
        if user_id is None:
            raise LookupError(f"активный пользователь {email} не найден")
        return user_id

    def _resolve_plan_version(
        self,
        connection: Connection,
        *,
        year: int,
        request: PlanVersionRequest,
        actor_id: int | None,
    ) -> int:
        # Версия находится по стабильному коду, а не по названию: название может меняться.
        plan_version_id = connection.execute(
            text("SELECT plan_version_id FROM plan_version WHERE year = :year AND code = :code"),
            {"year": year, "code": request.code},
        ).scalar_one_or_none()
        if plan_version_id is None:
            plan_version_id = connection.execute(
                text(
                    "INSERT INTO plan_version (year, code, name, status, created_by) "
                    "VALUES (:year, :code, :name, 'DRAFT', :created_by) RETURNING plan_version_id"
                ),
                {
                    "year": year,
                    "code": request.code,
                    "name": request.name,
                    "created_by": actor_id,
                },
            ).scalar_one()
        return plan_version_id

    def _plan_version_name_owner(
        self, connection: Connection, year: int, request: PlanVersionRequest
    ) -> str | None:
        """Код другой версии года с тем же названием: новую версию завести нельзя."""
        existing = connection.execute(
            text("SELECT 1 FROM plan_version WHERE year = :year AND code = :code"),
            {"year": year, "code": request.code},
        ).scalar_one_or_none()
        if existing is not None:
            return None
        return connection.execute(
            text("SELECT code FROM plan_version WHERE year = :year AND name = :name"),
            {"year": year, "name": request.name},
        ).scalar_one_or_none()

    def activate_plan_version(
        self, plan_version_id: int, *, actor_email: str | None = None
    ) -> plan_activation.ActivationResult:
        """Делает версию плана активной отдельным шагом (legacy-миграция, CLI).

        Та же доменная активация, что у Admin API (D86): блокировка версий года, проверка
        применённых данных, архивирование прежней активной версии и аудит в одной транзакции.
        """
        with self._engine.begin() as connection:
            actor_id = self.resolve_actor(connection, actor_email)
            return plan_activation.activate_plan_version(
                connection,
                plan_version_id,
                changed_by=actor_id,
                occurred_at=datetime.now(UTC),
            )

    def _activate_requested_plan_version(
        self,
        outcome: ImportOutcome,
        plan_version: PlanVersionRequest | None,
        *,
        actor_email: str | None,
    ) -> None:
        """CLI `--activate-plan-version`: только после успешного применения данных (D33)."""
        if (
            plan_version is None
            or not plan_version.activate
            or not outcome.applied
            or outcome.plan_version_id is None
        ):
            return
        self.activate_plan_version(outcome.plan_version_id, actor_email=actor_email)
        outcome.plan_version_activated = True

    def _find_duplicates(self, connection: Connection, sha256: str) -> tuple[int, ...]:
        rows = connection.execute(
            text("SELECT batch_id FROM import_batch WHERE file_sha256 = :sha256 ORDER BY batch_id"),
            {"sha256": sha256},
        ).scalars()
        return tuple(rows)

    def _blocking_duplicate(self, connection: Connection, sha256: str) -> int | None:
        """Последняя загрузка того же файла, которая ждёт применения или применена."""
        return connection.execute(
            text(
                "SELECT batch_id FROM import_batch "
                "WHERE file_sha256 = :sha256 AND status = ANY(:statuses) "
                "ORDER BY batch_id DESC LIMIT 1"
            ),
            {"sha256": sha256, "statuses": sorted(DUPLICATE_BLOCKING_STATUSES)},
        ).scalar_one_or_none()

    # --- загрузка файла ------------------------------------------------------------

    def import_file(
        self,
        path: Path | str,
        *,
        expected_dataset_type: str | None = None,
        plan_version: PlanVersionRequest | None = None,
        limits_year: int | None = None,
        actor_email: str | None = None,
        apply: bool = True,
        comment: str | None = None,
    ) -> ImportOutcome:
        """Принимает файл с диска (CLI), проверяет его и (по умолчанию) применяет данные."""
        path = Path(path)
        try:
            payload = self._read_payload(path)
        except WorkbookReadError as exc:
            rejection = ValidationResult()
            rejection.add(exc.code, exc.message)
            raise ImportRejected(rejection.issues) from exc
        return self.import_payload(
            payload,
            file_name=path.name,
            expected_dataset_type=expected_dataset_type,
            plan_version=plan_version,
            limits_year=limits_year,
            actor_email=actor_email,
            apply=apply,
            comment=comment,
        )

    def import_payload(
        self,
        payload: bytes,
        *,
        file_name: str,
        expected_dataset_type: str | None = None,
        plan_version: PlanVersionRequest | None = None,
        limits_year: int | None = None,
        actor_email: str | None = None,
        apply: bool = True,
        comment: str | None = None,
        reject_duplicates: bool = False,
    ) -> ImportOutcome:
        """Принимает содержимое файла: общая точка входа CLI и Admin API.

        `file_name` — только метаданные (`import_batch.file_name`), в путь хранилища не
        попадает. `reject_duplicates` включает политику Admin API (D79): вместо второго батча
        с предупреждением `DUPLICATE_FILE` поднимается `DuplicateImportError`.

        `limits_year` — год, выбранный пользователем при загрузке лимитов (D145). Для
        остальных наборов данных он не используется.
        """
        started = time.monotonic()
        rejection = ValidationResult()

        try:
            safety.check_file(payload, self._limits)
        except WorkbookReadError as exc:
            rejection.add(exc.code, exc.message)
            raise ImportRejected(rejection.issues) from exc

        file_sha256 = _sha256(payload)

        with self._engine.connect() as connection:
            if reject_duplicates:
                # Быстрый отказ до разбора; окончательная проверка — в транзакции регистрации.
                duplicate = self._blocking_duplicate(connection, file_sha256)
                if duplicate is not None:
                    raise DuplicateImportError(duplicate)
            references = load_reference_data(connection)

        parse_result = parse_workbook(
            payload,
            references=references,
            expected_dataset_type=expected_dataset_type,
            max_rows=self._limits.max_rows,
            upload_year=limits_year,
        )
        dataset_type = parse_result.dataset_type
        if dataset_type is None:
            raise ImportRejected(parse_result.validation.issues)

        try:
            covered = scope.covered_periods(dataset_type, parse_result.records)
        except scope.ScopeUndeterminedError as exc:
            parse_result.validation.add(
                errors.SCOPE_UNDETERMINED,
                "не удалось определить ни одного периода: батч не создан",
            )
            raise ImportRejected(parse_result.validation.issues) from exc

        period_from, period_to = scope.scope_bounds(covered)
        year = period_from // 100

        if dataset_type == "FIN_PLAN" and plan_version is None:
            parse_result.validation.add(
                errors.SCOPE_UNDETERMINED,
                "для загрузки плана нужно указать версию плана",
            )
            raise ImportRejected(parse_result.validation.issues)

        if dataset_type == "FIN_PLAN" and plan_version is not None:
            with self._engine.connect() as connection:
                taken_by = self._plan_version_name_owner(connection, year, plan_version)
            if taken_by is not None:
                parse_result.validation.add(
                    errors.PLAN_VERSION_CONFLICT,
                    f"в {year} году название версии плана уже занято версией с кодом {taken_by}",
                )
                raise ImportRejected(parse_result.validation.issues)

        batch_uuid = storage.new_batch_uuid()
        staging_key = storage.build_staging_key(batch_uuid)
        final_key = storage.build_storage_key(year, dataset_type, batch_uuid)
        summary_key = storage.sibling_key(final_key, summary.SUMMARY_FILE_NAME)
        self._storage.stage(staging_key, payload)

        try:
            self._storage.finalize(staging_key, final_key)
            if not parse_result.validation.has_errors:
                # Сводка — только для проверенного файла: частичные суммы вводят в заблуждение.
                self._storage.stage(
                    summary_key,
                    summary.to_json(
                        summary.build_summary(
                            dataset_type, parse_result.records, references, covered
                        )
                    ),
                )
            outcome = self._register_batch(
                dataset_type=dataset_type,
                parse_result=parse_result,
                payload_size=len(payload),
                file_name=file_name,
                file_sha256=file_sha256,
                storage_key=final_key,
                covered=covered,
                period_from=period_from,
                period_to=period_to,
                year=year,
                plan_version=plan_version,
                actor_email=actor_email,
                comment=comment,
                reject_duplicates=reject_duplicates,
            )
        except Exception:
            # Файл без батча — мусор в хранилище: убираем все возможные копии.
            self._storage.delete(staging_key)
            self._storage.delete(final_key)
            self._storage.delete(summary_key)
            raise

        if apply and not parse_result.validation.has_errors:
            self._apply_batch(outcome, parse_result, actor_email=actor_email)
            self._activate_requested_plan_version(outcome, plan_version, actor_email=actor_email)

        logger.info(
            "import finished: batch=%s dataset=%s status=%s rows_total=%s rows_valid=%s "
            "rows_rejected=%s periods=%s-%s applied=%s duration_ms=%s",
            outcome.batch_id,
            outcome.dataset_type,
            outcome.status,
            parse_result.rows_total,
            parse_result.rows_valid,
            parse_result.rows_rejected,
            period_from,
            period_to,
            outcome.applied,
            int((time.monotonic() - started) * 1000),
        )
        return outcome

    def import_records(
        self,
        result: ParseResult,
        *,
        source_file_name: str,
        source_sha256: str,
        source_size: int,
        storage_key: str,
        source_system: str,
        plan_version: PlanVersionRequest | None = None,
        actor_email: str | None = None,
        apply: bool = True,
        comment: str | None = None,
    ) -> ImportOutcome:
        """Загружает уже нормализованные записи, минуя разбор файла.

        Точка входа для слоя извлечения legacy-данных (D32): батч, версии, статусы
        периодов и откат остаются теми же, отличается только способ получения записей.
        Файл источника сохраняет вызывающий код: один файл может быть источником
        нескольких наборов данных.
        """
        dataset_type = result.dataset_type
        if dataset_type is None:
            raise ValueError("в нормализованном результате не указан набор данных")

        try:
            covered = scope.covered_periods(dataset_type, result.records)
        except scope.ScopeUndeterminedError as exc:
            result.validation.add(
                errors.SCOPE_UNDETERMINED,
                "не удалось определить ни одного периода: батч не создан",
            )
            raise ImportRejected(result.validation.issues) from exc

        period_from, period_to = scope.scope_bounds(covered)
        outcome = self._register_batch(
            dataset_type=dataset_type,
            parse_result=result,
            payload_size=source_size,
            file_name=source_file_name,
            file_sha256=source_sha256,
            storage_key=storage_key,
            covered=covered,
            period_from=period_from,
            period_to=period_to,
            year=period_from // 100,
            plan_version=plan_version,
            actor_email=actor_email,
            comment=comment,
            source_system=source_system,
        )
        if apply and not result.validation.has_errors:
            self._apply_batch(outcome, result, actor_email=actor_email)
            self._activate_requested_plan_version(outcome, plan_version, actor_email=actor_email)
        logger.info(
            "legacy import: batch=%s dataset=%s status=%s rows=%s periods=%s-%s applied=%s",
            outcome.batch_id,
            outcome.dataset_type,
            outcome.status,
            result.rows_valid,
            period_from,
            period_to,
            outcome.applied,
        )
        return outcome

    def _register_batch(
        self,
        *,
        dataset_type: str,
        parse_result: ParseResult,
        payload_size: int,
        file_name: str,
        file_sha256: str,
        storage_key: str,
        covered: tuple[int, ...],
        period_from: int,
        period_to: int,
        year: int,
        plan_version: PlanVersionRequest | None,
        actor_email: str | None,
        comment: str | None,
        source_system: str = SOURCE_SYSTEM_EXCEL,
        reject_duplicates: bool = False,
    ) -> ImportOutcome:
        """Транзакция метаданных: батч, ошибки и статус по результатам валидации."""
        with self._engine.begin() as connection:
            actor_id = self.resolve_actor(connection, actor_email)
            if reject_duplicates:
                # Блокировка по SHA256 сериализует одновременные загрузки одного файла:
                # вторая дождётся фиксации первой и увидит её батч.
                connection.execute(
                    text("SELECT pg_advisory_xact_lock(hashtext(:namespace), hashtext(:sha256))"),
                    {"namespace": _DUPLICATE_LOCK_NAMESPACE, "sha256": file_sha256},
                )
                duplicate = self._blocking_duplicate(connection, file_sha256)
                if duplicate is not None:
                    raise DuplicateImportError(duplicate)
            duplicates = self._find_duplicates(connection, file_sha256)

            plan_version_id = None
            if plan_version is not None and dataset_type == "FIN_PLAN":
                plan_version_id = self._resolve_plan_version(
                    connection, year=year, request=plan_version, actor_id=actor_id
                )

            versioning.lock_dataset(connection, dataset_type, plan_version_id)
            version_no = versioning.next_version_no(connection, dataset_type, year)

            batch_id = connection.execute(
                text(
                    "INSERT INTO import_batch "
                    "(dataset_type, status, source_system, year, version_no, period_from, "
                    " period_to, plan_version_id, file_name, file_size, file_sha256, "
                    " stored_path, template_version, unit, rows_total, rows_ignored_empty, "
                    " rows_valid, rows_rejected, uploaded_by, comment) "
                    "VALUES (:dataset_type, :status, :source_system, :year, :version_no, "
                    " :period_from, :period_to, :plan_version_id, :file_name, :file_size, "
                    " :file_sha256, :stored_path, :template_version, :unit, :rows_total, "
                    " :rows_ignored_empty, :rows_valid, :rows_rejected, :uploaded_by, :comment) "
                    "RETURNING batch_id"
                ),
                {
                    "dataset_type": dataset_type,
                    "status": lifecycle.UPLOADED,
                    "source_system": source_system,
                    "year": year,
                    "version_no": version_no,
                    "period_from": period_from,
                    "period_to": period_to,
                    "plan_version_id": plan_version_id,
                    "file_name": file_name,
                    "file_size": payload_size,
                    "file_sha256": file_sha256,
                    "stored_path": storage_key,
                    # У legacy-источника шаблона нет: версия остаётся NULL.
                    "template_version": (
                        None
                        if parse_result.template_version is None
                        else str(parse_result.template_version)
                    ),
                    "unit": parse_result.unit,
                    "rows_total": parse_result.rows_total,
                    "rows_ignored_empty": parse_result.rows_ignored_empty,
                    "rows_valid": parse_result.rows_valid,
                    "rows_rejected": parse_result.rows_rejected,
                    "uploaded_by": actor_id,
                    "comment": comment,
                },
            ).scalar_one()

            lifecycle.transition(connection, batch_id, lifecycle.VALIDATING)
            if duplicates:
                parse_result.validation.add(
                    errors.DUPLICATE_FILE,
                    "файл с таким SHA256 уже загружался: "
                    + ", ".join(str(item) for item in duplicates),
                    severity=SEVERITY_WARNING,
                )
            error_report.save_issues(connection, batch_id, parse_result.validation.issues)

            if parse_result.validation.has_errors:
                status = lifecycle.transition(connection, batch_id, lifecycle.VALIDATION_FAILED)
                action = "IMPORT_VALIDATION_FAILED"
            else:
                status = lifecycle.transition(
                    connection, batch_id, lifecycle.VALIDATED, validated_at=True
                )
                action = "IMPORT_VALIDATED"

            _audit(
                connection,
                action=action,
                entity="import_batch",
                entity_id=str(batch_id),
                user_id=actor_id,
                payload={
                    "dataset_type": dataset_type,
                    "version_no": version_no,
                    "period_from": period_from,
                    "period_to": period_to,
                    "rows_total": parse_result.rows_total,
                    "rows_valid": parse_result.rows_valid,
                    "rows_rejected": parse_result.rows_rejected,
                    "errors": len(parse_result.validation.errors),
                },
            )

        return ImportOutcome(
            dataset_type=dataset_type,
            batch_id=batch_id,
            status=status,
            validation=parse_result.validation,
            storage_key=storage_key,
            file_sha256=file_sha256,
            covered_periods=covered,
            version_no=version_no,
            unit=parse_result.unit,
            plan_version_id=plan_version_id,
            duplicate_of=duplicates,
            source_system=source_system,
            rows={
                "total": parse_result.rows_total,
                "valid": parse_result.rows_valid,
                "rejected": parse_result.rows_rejected,
                "ignored_empty": parse_result.rows_ignored_empty,
            },
        )

    def _apply_batch(
        self,
        outcome: ImportOutcome,
        parse_result: ParseResult,
        *,
        actor_email: str | None,
        cancel_on_closed: bool = True,
        selected_periods: Sequence[int] | None = None,
    ) -> ImportOutcome:
        """Транзакция применения: строки, активные версии и статусы периодов.

        `cancel_on_closed=False` (Admin API): закрытый период не отменяет батч — он остаётся
        `VALIDATED`, и после переоткрытия периода его можно применить.

        `selected_periods` — месяцы актуализации (D150): строки файла пишутся целиком, а
        активной версией загрузка становится только в них. Закрытый месяц среди выбранных
        отклоняет операцию целиком — частичного успеха нет.

        Дата актуализации актуализированных месяцев ставится здесь же, по серверному времени
        успешного применения (D156): файл применился — значит данные месяца обновлены сегодня.
        Отдельно её никто не вводит. Не применилось — дата не изменилась: запись идёт в той
        же транзакции. Годовые наборы даты не ставят: месяц ими не обновляется.

        Единственная точка применения для CLI, legacy-слоя и Admin API: здесь же проверяется
        инвариант лимитов (D81) — до транзакции и без отмены батча.
        """
        activated = _selected_or_all(outcome, selected_periods)
        ensure_apply_allowed(outcome.dataset_type, outcome.batch_id, outcome.source_system)
        template = spec.get_template(outcome.dataset_type)
        try:
            with self._engine.begin() as connection:
                actor_id = self.resolve_actor(connection, actor_email)
                # Порядок блокировок (versioning): набор данных, строка батча, проверки, записи.
                # Та же блокировка набора у отката, закрытия и переоткрытия периода — проверка
                # «период не закрыт» ниже не может разойтись с записью данных.
                versioning.lock_dataset(connection, outcome.dataset_type, outcome.plan_version_id)
                status = lifecycle.current_status(connection, outcome.batch_id)
                if status != lifecycle.VALIDATED:
                    # Параллельное применение того же батча уже завершилось: строки не вставляются.
                    raise BatchNotApplicableError(outcome.batch_id, status)
                periods.assert_not_closed(connection, outcome.dataset_type, activated)

                apply_module.apply_records(
                    connection,
                    dataset_type=outcome.dataset_type,
                    records=parse_result.records,
                    batch_id=outcome.batch_id,
                    sheet_title=template.sheet_title,
                    plan_version_id=outcome.plan_version_id,
                    measure=spec.HEADCOUNT_MEASURES.get(outcome.dataset_type),
                )
                replaced = versioning.activate(
                    connection,
                    dataset_type=outcome.dataset_type,
                    plan_version_id=outcome.plan_version_id,
                    period_ids=activated,
                    batch_id=outcome.batch_id,
                    changed_by=actor_id,
                )
                outcome.status = lifecycle.transition(
                    connection,
                    outcome.batch_id,
                    lifecycle.APPLIED,
                    applied_at=True,
                    applied_by=actor_id,
                )
                superseded = []
                for previous in {item for item in replaced.values() if item is not None}:
                    if lifecycle.refresh_activity(connection, previous) == lifecycle.SUPERSEDED:
                        superseded.append(previous)
                outcome.superseded_batches = tuple(sorted(superseded))
                outcome.opened_periods = periods.open_after_apply(
                    connection,
                    dataset_type=outcome.dataset_type,
                    period_ids=activated,
                    batch_id=outcome.batch_id,
                    changed_by=actor_id,
                )
                if scope.covers_months(outcome.dataset_type):
                    # Дата актуализации месяца — дата успешного применения (D156). Серверная:
                    # ни дата операции в файле, ни время его изменения, ни часы браузера к
                    # свежести данных отношения не имеют. Меняются только актуализированные
                    # месяцы — остальные месяцы файла остаются со своими датами.
                    applied_on = self._clock().date()
                    change = periods.set_actualization_date(
                        connection,
                        period_ids=activated,
                        value=applied_on,
                        changed_by=actor_id,
                    )
                    _audit(
                        connection,
                        action=periods.ACTUALIZATION_AUDIT_ACTION,
                        entity="period_actualization",
                        entity_id=str(outcome.batch_id),
                        user_id=actor_id,
                        payload={
                            "batch_id": outcome.batch_id,
                            "version_no": outcome.version_no,
                            "periods": list(activated),
                            "new_date": change.new_value.isoformat(),
                            "previous_dates": {
                                str(period_id): None if before is None else before.isoformat()
                                for period_id, before in change.previous
                            },
                            # Дату поставило применение загрузки, а не отдельное действие.
                            "source": "IMPORT_APPLY",
                        },
                    )
                outcome.applied = True
                _audit(
                    connection,
                    action="IMPORT_APPLIED",
                    entity="import_batch",
                    entity_id=str(outcome.batch_id),
                    user_id=actor_id,
                    payload={
                        "dataset_type": outcome.dataset_type,
                        "periods": list(outcome.covered_periods),
                        "rows": outcome.rows,
                        "superseded": outcome.superseded_batches,
                    },
                )
        except BatchNotApplicableError:
            raise
        except periods.ClosedPeriodError as exc:
            if not cancel_on_closed:
                raise
            self._cancel(outcome, errors.PERIOD_CLOSED, str(exc))
            return outcome
        except Exception:  # применение прервано: бизнес-строк не осталось
            # Полная техническая причина — только оператору: текст исключения сюда не
            # попадает, иначе он осел бы в `import_error.message` и ушёл в интерфейс.
            logger.exception(
                "import apply failed: batch=%s dataset=%s",
                outcome.batch_id,
                outcome.dataset_type,
            )
            self._cancel(outcome, errors.APPLY_FAILED, APPLY_FAILED_MESSAGE)
            raise
        return outcome

    def _cancel(self, outcome: ImportOutcome, code: str, message: str) -> None:
        """Отменяет батч отдельной транзакцией: транзакция применения уже откачена."""
        with self._engine.begin() as connection:
            outcome.status = lifecycle.transition(connection, outcome.batch_id, lifecycle.CANCELLED)
            issue = outcome.validation.add(code, message)
            error_report.save_issues(connection, outcome.batch_id, [issue])
        outcome.applied = False
        logger.warning(
            "import cancelled: batch=%s dataset=%s code=%s",
            outcome.batch_id,
            outcome.dataset_type,
            code,
        )

    # --- применение проверенной загрузки (Admin API) ------------------------------------

    def apply_validated_batch(
        self,
        batch_id: int,
        *,
        actor_email: str | None,
        selected_periods: Sequence[int] | None = None,
    ) -> ImportOutcome:
        """Применяет ранее проверенную загрузку шаблона отдельным шагом (D80).

        Нормализованные записи между проверкой и применением нигде не хранятся, поэтому файл
        читается из хранилища, сверяется с SHA256 батча и проверяется заново тем же парсером.
        Строки, активные версии, статусы периодов и аудит — существующий `_apply_batch`.

        `selected_periods` — месяцы, которые актуализирует эта загрузка (D150). Строки файла
        записываются целиком: они принадлежат загрузке. Активной версией она становится
        только в выбранных месяцах, остальные остаются на своих версиях. `None` — вся
        область файла, как раньше.

        Дата актуализации выбранных месяцев ставится автоматически по времени успешного
        применения (D156).
        """
        with self._engine.connect() as connection:
            batch = connection.execute(
                text(
                    "SELECT dataset_type, status, source_system, year, period_from, period_to, "
                    "       plan_version_id, file_sha256, stored_path, version_no, unit, "
                    "       rows_valid "
                    "FROM import_batch WHERE batch_id = :batch_id"
                ),
                {"batch_id": batch_id},
            ).one_or_none()
            if batch is None:
                raise BatchNotFoundError(batch_id)
            references = load_reference_data(connection)

        if batch.status == lifecycle.VALIDATION_FAILED:
            raise BatchHasErrorsError(batch_id)
        if batch.status != lifecycle.VALIDATED:
            raise BatchNotApplicableError(batch_id, batch.status)
        # Та же проверка, что в `_apply_batch`, — раньше, чтобы не перечитывать файл.
        ensure_apply_allowed(batch.dataset_type, batch_id, batch.source_system)
        if batch.source_system != SOURCE_SYSTEM_EXCEL:
            raise ApplyNotAllowedError(batch_id, ApplyNotAllowedError.UNSUPPORTED_SOURCE)

        payload = self._stored_payload(batch_id, batch.stored_path, batch.file_sha256)
        parse_result = parse_workbook(
            payload,
            references=references,
            expected_dataset_type=batch.dataset_type,
            max_rows=self._limits.max_rows,
            # Год загрузки выбран пользователем при загрузке и сохранён в батче (D145):
            # повторная проверка обязана разбирать файл на тех же условиях.
            upload_year=batch.year,
        )
        if parse_result.validation.has_errors:
            self._cancel_after_revalidation(batch_id, parse_result.validation)
            raise BatchHasErrorsError(batch_id, revalidation=True)

        try:
            covered = scope.covered_periods(batch.dataset_type, parse_result.records)
        except scope.ScopeUndeterminedError as exc:
            raise StoredFileMismatchError(f"загрузка {batch_id}: scope не определён") from exc
        if (
            scope.scope_bounds(covered) != (batch.period_from, batch.period_to)
            or parse_result.rows_valid != batch.rows_valid
        ):
            raise StoredFileMismatchError(
                f"загрузка {batch_id}: повторный разбор не совпадает с результатом проверки"
            )

        outcome = ImportOutcome(
            dataset_type=batch.dataset_type,
            batch_id=batch_id,
            status=batch.status,
            validation=parse_result.validation,
            storage_key=batch.stored_path,
            file_sha256=batch.file_sha256,
            covered_periods=covered,
            version_no=batch.version_no,
            unit=batch.unit,
            plan_version_id=batch.plan_version_id,
            source_system=batch.source_system,
            rows={
                "total": parse_result.rows_total,
                "valid": parse_result.rows_valid,
                "rejected": parse_result.rows_rejected,
                "ignored_empty": parse_result.rows_ignored_empty,
            },
        )
        self._apply_batch(
            outcome,
            parse_result,
            actor_email=actor_email,
            cancel_on_closed=False,
            selected_periods=selected_periods,
        )
        logger.info(
            "validated import applied: batch=%s dataset=%s periods=%s-%s superseded=%s",
            batch_id,
            batch.dataset_type,
            batch.period_from,
            batch.period_to,
            list(outcome.superseded_batches),
        )
        return outcome

    def _stored_payload(self, batch_id: int, storage_key: str, expected_sha256: str) -> bytes:
        """Оригинал батча из хранилища; файл обязан совпадать с проверенным байт в байт."""
        try:
            payload = self._storage.read(storage_key)
        except (OSError, storage.StorageKeyError) as exc:
            raise StoredFileMismatchError(
                f"загрузка {batch_id}: сохранённый файл недоступен"
            ) from exc
        if _sha256(payload) != expected_sha256:
            raise StoredFileMismatchError(
                f"загрузка {batch_id}: SHA256 сохранённого файла не совпадает с батчем"
            )
        try:
            safety.check_file(payload, self._limits)
        except WorkbookReadError as exc:
            raise StoredFileMismatchError(
                f"загрузка {batch_id}: сохранённый файл не проходит проверку ({exc.code})"
            ) from exc
        return payload

    def _cancel_after_revalidation(self, batch_id: int, validation: ValidationResult) -> None:
        """Батч, не прошедший повторную проверку, отменяется с сохранением новых ошибок."""
        reason = ValidationIssue(
            code=errors.APPLY_FAILED,
            message="файл не прошёл повторную проверку перед применением",
        )
        with self._engine.begin() as connection:
            status = lifecycle.current_status(connection, batch_id)
            if status != lifecycle.VALIDATED:
                raise BatchNotApplicableError(batch_id, status)
            lifecycle.transition(connection, batch_id, lifecycle.CANCELLED)
            error_report.save_issues(connection, batch_id, [reason, *validation.errors])
        logger.warning(
            "import cancelled: batch=%s code=%s errors=%s",
            batch_id,
            errors.APPLY_FAILED,
            len(validation.errors),
        )

    # --- прочие операции ------------------------------------------------------------

    def rollback_import(
        self, batch_id: int, *, reason: str, actor_email: str | None = None
    ) -> rollback.RollbackResult:
        with self._engine.begin() as connection:
            actor_id = self.resolve_actor(connection, actor_email)
            result = rollback.rollback_batch(
                connection, batch_id, reason=reason, changed_by=actor_id
            )
        logger.info(
            "import rolled back: batch=%s dataset=%s periods=%s",
            result.batch_id,
            result.dataset_type,
            list(result.periods),
        )
        return result

    def activate_version(
        self,
        batch_id: int,
        *,
        periods: Sequence[int] | None = None,
        actor_email: str | None = None,
    ) -> activation.ActivationResult:
        """Делает сохранённую версию активной (D138) в выбранных периодах (D140).

        Файл повторно не загружается и бизнес-строки не меняются: переключаются указатели
        активных версий. `periods = None` — весь scope версии; периоды вне выбора остаются
        на своих версиях. Если выбранное уже активно — операция безопасна и ничего не пишет.
        """
        with self._engine.begin() as connection:
            actor_id = self.resolve_actor(connection, actor_email)
            result = activation.activate_batch(
                connection, batch_id, selected=periods, changed_by=actor_id
            )
        logger.info(
            "import version activated: batch=%s dataset=%s changed=%s selected=%s periods=%s",
            result.batch_id,
            result.dataset_type,
            result.changed,
            list(result.selected),
            list(result.periods),
        )
        return result

    def cancel_import(
        self, batch_id: int, *, actor_email: str | None = None
    ) -> cancellation.CancellationResult:
        """Отменяет непринятую загрузку и убирает её файл (D139). Запись и аудит остаются."""
        with self._engine.begin() as connection:
            actor_id = self.resolve_actor(connection, actor_email)
            result = cancellation.cancel_batch(
                connection, batch_id, files=self._storage, changed_by=actor_id
            )
        logger.info(
            "import cancelled: batch=%s dataset=%s changed=%s file_removed=%s",
            result.batch_id,
            result.dataset_type,
            result.changed,
            result.file_removed,
        )
        return result

    def delete_stored_file(
        self, batch_id: int, *, actor_email: str | None = None
    ) -> file_removal.FileDeletionResult:
        """Удаляет оригинал файла загрузки (D149). Данные, версии и аудит остаются."""
        with self._engine.begin() as connection:
            actor_id = self.resolve_actor(connection, actor_email)
            result = file_removal.delete_stored_file(
                connection, batch_id, files=self._storage, changed_by=actor_id
            )
        logger.info(
            "import file deleted: batch=%s dataset=%s changed=%s",
            result.batch_id,
            result.dataset_type,
            result.changed,
        )
        return result

    def change_period_status(
        self,
        dataset_type: str,
        period_id: int,
        *,
        to_status: str,
        reason: str,
        actor_email: str | None = None,
    ) -> periods.PeriodChange:
        """Явное закрытие (`CLOSED`) или переоткрытие (`OPEN`) периода — для CLI и Admin API.

        Аудит — только о совершённом переходе: период, уже находившийся в нужном статусе к
        моменту получения блокировки, повторно не закрывался и не переоткрывался.
        """
        if to_status == periods.CLOSED:
            change_status, action = periods.close_period, "PERIOD_CLOSED"
        elif to_status == periods.OPEN:
            change_status, action = periods.reopen_period, "PERIOD_REOPENED"
        else:
            raise periods.PeriodStatusError(f"явный переход в статус {to_status} не поддерживается")
        with self._engine.begin() as connection:
            actor_id = self.resolve_actor(connection, actor_email)
            change = change_status(
                connection,
                dataset_type=dataset_type,
                period_id=period_id,
                reason=reason,
                changed_by=actor_id,
            )
            if change.changed:
                _audit(
                    connection,
                    action=action,
                    entity="period_data_status",
                    entity_id=f"{dataset_type}:{period_id}",
                    user_id=actor_id,
                    payload={
                        "dataset_type": dataset_type,
                        "period_id": period_id,
                        "reason": reason,
                    },
                )
        return change

    def reopen_period(
        self,
        dataset_type: str,
        period_id: int,
        *,
        reason: str,
        actor_email: str | None = None,
    ) -> str:
        return self.change_period_status(
            dataset_type, period_id, to_status=periods.OPEN, reason=reason, actor_email=actor_email
        ).to_status

    def close_period(
        self,
        dataset_type: str,
        period_id: int,
        *,
        reason: str,
        actor_email: str | None = None,
    ) -> str:
        return self.change_period_status(
            dataset_type,
            period_id,
            to_status=periods.CLOSED,
            reason=reason,
            actor_email=actor_email,
        ).to_status

    def describe_import(self, batch_id: int) -> dict[str, object]:
        """Сводка по загрузке для CLI: метаданные, периоды и первые замечания."""
        with self._engine.connect() as connection:
            batch = (
                connection.execute(
                    text(
                        "SELECT batch_id, dataset_type, status, year, version_no, period_from, "
                        "       period_to, plan_version_id, file_name, file_size, file_sha256, "
                        "       stored_path, template_version, unit, rows_total, rows_valid, "
                        "       rows_rejected, rows_ignored_empty, uploaded_at, applied_at "
                        "FROM import_batch WHERE batch_id = :batch_id"
                    ),
                    {"batch_id": batch_id},
                )
                .mappings()
                .one_or_none()
            )
            if batch is None:
                raise LookupError(f"загрузка {batch_id} не найдена")
            active = versioning.active_periods(connection, batch_id)
            issues = (
                connection.execute(
                    text(
                        "SELECT severity, error_code, sheet, row_no, column_name, message "
                        "FROM import_error WHERE batch_id = :batch_id ORDER BY id LIMIT 20"
                    ),
                    {"batch_id": batch_id},
                )
                .mappings()
                .all()
            )
        return {
            "batch": dict(batch),
            "active_periods": list(active),
            "issues": [dict(issue) for issue in issues],
        }


def build_limits(settings: Settings) -> safety.SafetyLimits:
    return safety.SafetyLimits(
        max_file_size_bytes=settings.import_max_file_size_bytes,
        max_uncompressed_size_bytes=settings.import_max_uncompressed_size_bytes,
        max_rows=settings.import_max_rows,
    )


def build_service(settings: Settings | None = None) -> ImportService:
    """Сервис с настройками окружения для CLI (Admin API собирает его в `AdminImportService`)."""
    settings = settings or get_settings()
    return ImportService(
        engine=get_engine(),
        file_storage=storage.LocalFileStorage(settings.import_storage_dir),
        limits=build_limits(settings),
    )
