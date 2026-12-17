"""Смена статуса периода сериализуется с применением и откатом загрузок.

Проверка «период не закрыт» и запись данных должны быть одной неделимой операцией: иначе
закрытие, зафиксированное между ними, пропускает данные в уже закрытый период. Результат
гонки не предсказывается заранее: тест сам выполняет обе операции в двух последовательных
порядках на реальной БД и требует, чтобы конкурентный результат совпал с одним из них.

Окно гонки создаётся детерминированно, без расчёта на время: первая операция
останавливается внутри своей транзакции — после проверки и под блокировкой набора. Что
вторая операция именно ждёт эту блокировку, доказывается по `pg_locks`, а не по тому, что
она «закончила позже».
"""

import threading
import time
from collections.abc import Callable
from datetime import date
from itertools import permutations
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, text

from app.services.imports.application import periods, versioning
from app.services.imports.application.import_service import ImportService
from tests.integration.conftest import truncate_business_tables
from tests.integration.imports_helpers import CATEGORY_FUEL, fact_row, references_of, write_workbook

DATASET = "FIN_FACT"
JAN = 202601
FEB = 202602
# Ограничение любого ожидания в тесте: зависание — провал, а не бесконечный прогон.
TIMEOUT = 30.0
POLL = 0.02

Operation = Callable[[], Any]


# --- инструменты гонки ----------------------------------------------------------------------


class Worker:
    """Операция в отдельном потоке; исключение сохраняется, а не теряется в потоке."""

    def __init__(self, name: str, action: Operation) -> None:
        self.name = name
        self.action = action
        self.result: Any = None
        self.error: BaseException | None = None
        self.thread = threading.Thread(target=self._run, name=name, daemon=True)

    def _run(self) -> None:
        try:
            self.result = self.action()
        except BaseException as exc:  # итог операции сравнивается с эталоном
            self.error = exc

    def start(self) -> "Worker":
        self.thread.start()
        return self

    @property
    def done(self) -> bool:
        return not self.thread.is_alive()

    def join(self) -> None:
        self.thread.join(TIMEOUT)
        if self.thread.is_alive():
            pytest.fail(f"{self.name} did not finish within {TIMEOUT}s")

    @property
    def outcome(self) -> str:
        """Исключение — по типу; смена статуса периода — вместе с возвращённым статусом."""
        if self.error is not None:
            return type(self.error).__name__
        return f"ok:{self.result}" if isinstance(self.result, str) else "ok"


class Pause:
    """Останавливает первый вызов обёрнутой функции до явного разрешения."""

    def __init__(self) -> None:
        self.reached = threading.Event()
        self.release = threading.Event()
        self._taken = threading.Lock()
        self._used = False

    def wrap(self, function: Callable[..., Any]) -> Callable[..., Any]:
        def paused(*args: Any, **kwargs: Any) -> Any:
            result = function(*args, **kwargs)
            with self._taken:
                first, self._used = not self._used, True
            if first:
                self.reached.set()
                if not self.release.wait(TIMEOUT):
                    raise TimeoutError("paused operation was never released")
            return result

        return paused


def waiting_for_dataset_lock(engine: Engine, dataset_type: str) -> bool:
    """Есть сессия, ожидающая advisory-блокировку именно этого набора данных."""
    with engine.connect() as connection:
        waiting = connection.execute(
            text(
                "SELECT count(*) FROM pg_locks "
                "WHERE locktype = 'advisory' AND NOT granted AND objsubid = 2 AND objid = 0 "
                "  AND classid::bigint = (hashtext(:key)::bigint & 4294967295)"
            ),
            {"key": f"{versioning.LOCK_NAMESPACE}:{dataset_type}"},
        ).scalar_one()
    return waiting > 0


def blocked_on_dataset_lock(engine: Engine, worker: Worker) -> bool:
    """Ждёт, пока вторая операция либо встанет в очередь за блокировкой, либо завершится."""
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        if waiting_for_dataset_lock(engine, DATASET):
            return True
        if worker.done:
            return False
        time.sleep(POLL)
    pytest.fail(f"{worker.name} neither finished nor waited for the dataset lock")


# --- состояние и инварианты -----------------------------------------------------------------


def snapshot(engine: Engine) -> dict[str, Any]:
    """Всё, что меняют операции: батчи, указатели, факты, статусы, журнал, аудит."""
    queries = {
        "batches": "SELECT batch_id, status FROM import_batch ORDER BY batch_id",
        "active": (
            "SELECT dataset_type, period_id, batch_id FROM dataset_version_active "
            "ORDER BY dataset_type, period_id"
        ),
        "facts": (
            "SELECT import_batch_id, period_id, count(*) FROM fact_finance "
            "GROUP BY import_batch_id, period_id ORDER BY import_batch_id, period_id"
        ),
        # Причина — часть состояния: пустая смена статуса не должна перезаписывать чужую.
        "period_status": (
            "SELECT period_id, status, reason FROM period_data_status ORDER BY period_id"
        ),
        "status_log": (
            "SELECT period_id, from_status, to_status, reason FROM period_status_log ORDER BY id"
        ),
        "audit": "SELECT action, entity_id FROM audit_log ORDER BY id",
    }
    with engine.connect() as connection:
        return {
            name: [tuple(row) for row in connection.execute(text(sql))]
            for name, sql in queries.items()
        }


def assert_invariants(engine: Engine) -> None:
    state = snapshot(engine)
    statuses = dict(state["batches"])
    # Указатель ведёт только на применённый батч, и у него есть строки в этом периоде.
    facts = {(batch, period) for batch, period, _ in state["facts"]}
    for _, period, batch in state["active"]:
        assert statuses[batch] == "APPLIED", state
        assert (batch, period) in facts, state
    # Журнал статусов — непрерывная цепочка, которая заканчивается текущим статусом.
    current = {period: status for period, status, _ in state["period_status"]}
    last: dict[int, str] = {}
    for period, from_status, to_status, _ in state["status_log"]:
        assert from_status == last.get(period, "NO_DATA"), state
        last[period] = to_status
    assert last == current, state
    # Аудит — только о совершённых действиях: одно событие на каждый реальный переход.
    actions = [action for action, _ in state["audit"]]
    transitions = [(frm, to) for _, frm, to, _ in state["status_log"]]
    assert actions.count("PERIOD_CLOSED") == transitions.count(("OPEN", "CLOSED")), state
    assert actions.count("PERIOD_REOPENED") == transitions.count(("CLOSED", "OPEN")), state
    ever_applied = sum(
        status in {"APPLIED", "SUPERSEDED", "ROLLED_BACK"} for status in statuses.values()
    )
    assert actions.count("IMPORT_APPLIED") == ever_applied, state
    rolled_back = sum(status == "ROLLED_BACK" for status in statuses.values())
    assert actions.count("IMPORT_ROLLED_BACK") == rolled_back, state


# --- сценарии -------------------------------------------------------------------------------


class Scenario:
    """Начальное состояние и две операции над одним набором данных."""

    def __init__(self, service: ImportService, engine: Engine, tmp_path: Path) -> None:
        self.service = service
        self.engine = engine
        self.tmp_path = tmp_path
        self._files = 0

    def reset(self) -> None:
        truncate_business_tables(self.engine)

    def _workbook(self, months: tuple[int, ...], amount: float) -> Path:
        self._files += 1
        rows = [fact_row(date(2026, month, 10), CATEGORY_FUEL, amount) for month in months]
        return write_workbook(
            self.tmp_path,
            DATASET,
            references_of(self.engine),
            rows,
            name=f"fact-{self._files}.xlsx",
        )

    def applied(self, months: tuple[int, ...], amount: float = 1.0) -> int:
        outcome = self.service.import_file(self._workbook(months, amount))
        assert outcome.applied, outcome.validation.errors
        return outcome.batch_id

    def validated(self, months: tuple[int, ...], amount: float = 2.0) -> int:
        outcome = self.service.import_file(self._workbook(months, amount), apply=False)
        assert outcome.status == "VALIDATED", outcome.validation.errors
        return outcome.batch_id

    def apply(self, batch_id: int) -> Operation:
        return lambda: self.service.apply_validated_batch(batch_id, actor_email=None)

    def rollback(self, batch_id: int) -> Operation:
        return lambda: self.service.rollback_import(batch_id, reason="откат загрузки")

    def close(self, period: int, reason: str = "закрытие месяца") -> Operation:
        return lambda: self.service.close_period(DATASET, period, reason=reason)

    def reopen(self, period: int, reason: str = "исправление данных") -> Operation:
        return lambda: self.service.reopen_period(DATASET, period, reason=reason)


def run_serial(
    scenario: Scenario, prepare: Callable[[Scenario], list[Operation]], order: tuple[int, ...]
) -> tuple[tuple[str, ...], dict[str, Any]]:
    """Операции строго друг за другом в заданном порядке; итог по исходным позициям."""
    scenario.reset()
    operations = prepare(scenario)
    outcomes = [""] * len(operations)
    for index in order:
        worker = Worker(f"serial-{index}", operations[index])
        worker.start().join()
        outcomes[index] = worker.outcome
    assert_invariants(scenario.engine)
    return tuple(outcomes), snapshot(scenario.engine)


def run_race(
    scenario: Scenario,
    monkeypatch: pytest.MonkeyPatch,
    prepare: Callable[[Scenario], list[Operation]],
    *,
    pause_in: tuple[Any, str],
) -> tuple[tuple[str, ...], dict[str, Any], bool]:
    """Первая операция останавливается под блокировкой, вторая стартует в это окно."""
    scenario.reset()
    first_op, second_op = prepare(scenario)
    pause = Pause()
    module, name = pause_in
    monkeypatch.setattr(module, name, pause.wrap(getattr(module, name)))

    first = Worker("first", first_op).start()
    second: Worker | None = None
    try:
        assert pause.reached.wait(TIMEOUT), "first operation did not reach the pause point"
        second = Worker("second", second_op).start()
        waited = blocked_on_dataset_lock(scenario.engine, second)
    finally:
        pause.release.set()
        first.join()
        if second is not None:
            second.join()
    monkeypatch.undo()
    assert second is not None
    assert_invariants(scenario.engine)
    return (first.outcome, second.outcome), snapshot(scenario.engine), waited


def assert_serializable(
    scenario: Scenario,
    monkeypatch: pytest.MonkeyPatch,
    prepare: Callable[[Scenario], list[Operation]],
    *,
    pause_in: tuple[Any, str],
) -> tuple[Any, Any]:
    """Возвращает оба последовательных эталона: «первая, затем вторая» и обратный."""
    first_then_second = run_serial(scenario, prepare, (0, 1))
    second_then_first = run_serial(scenario, prepare, (1, 0))
    outcomes, state, waited = run_race(scenario, monkeypatch, prepare, pause_in=pause_in)

    assert (outcomes, state) in (first_then_second, second_then_first), (
        f"race result matches no sequential order: outcomes={outcomes}"
    )
    # Первая операция держит блокировку, поэтому вторая обязана была её дождаться — и тогда
    # итог совпадает с порядком «первая, затем вторая».
    assert waited, "second operation did not wait for the dataset lock"
    assert (outcomes, state) == first_then_second
    return first_then_second, second_then_first


# --- применение и откат против смены статуса ------------------------------------------------


def test_close_during_apply_waits_and_closes_the_applied_period(
    import_service: ImportService, clean_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Исходный TOCTOU: закрытие между проверкой периода и записью данных."""
    scenario = Scenario(import_service, clean_db, tmp_path)

    def prepare(s: Scenario) -> list[Operation]:
        s.applied((2,))
        return [s.apply(s.validated((2,))), s.close(FEB)]

    assert_serializable(scenario, monkeypatch, prepare, pause_in=(periods, "assert_not_closed"))


def test_apply_during_close_waits_and_is_refused(
    import_service: ImportService, clean_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scenario = Scenario(import_service, clean_db, tmp_path)

    def prepare(s: Scenario) -> list[Operation]:
        s.applied((2,))
        return [s.close(FEB), s.apply(s.validated((2,)))]

    assert_serializable(scenario, monkeypatch, prepare, pause_in=(periods, "close_period"))


def test_close_during_rollback_of_last_version_waits(
    import_service: ImportService, clean_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Без сериализации: откат удалял последнюю версию, а закрытие успевало раньше — закрытый
    период без данных, которого не даёт ни один последовательный порядок."""
    scenario = Scenario(import_service, clean_db, tmp_path)

    def prepare(s: Scenario) -> list[Operation]:
        return [s.rollback(s.applied((2,))), s.close(FEB)]

    assert_serializable(scenario, monkeypatch, prepare, pause_in=(periods, "assert_not_closed"))


def test_rollback_during_close_waits_and_is_refused(
    import_service: ImportService, clean_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scenario = Scenario(import_service, clean_db, tmp_path)

    def prepare(s: Scenario) -> list[Operation]:
        batch = s.applied((2,))
        return [s.close(FEB), s.rollback(batch)]

    assert_serializable(scenario, monkeypatch, prepare, pause_in=(periods, "close_period"))


def test_apply_during_reopen_waits_and_sees_the_open_period(
    import_service: ImportService, clean_db: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Переоткрытие первым: применение дожидается его и действует по обычным правилам."""
    scenario = Scenario(import_service, clean_db, tmp_path)

    def prepare(s: Scenario) -> list[Operation]:
        s.applied((2,))
        s.close(FEB)()
        return [s.reopen(FEB), s.apply(s.validated((2,)))]

    assert_serializable(scenario, monkeypatch, prepare, pause_in=(periods, "reopen_period"))


# --- две одинаковые смены статуса -----------------------------------------------------------


@pytest.mark.parametrize("mutation", ["close", "reopen"])
def test_repeated_status_change_is_applied_once(
    import_service: ImportService,
    clean_db: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    """Вторая смена после ожидания видит уже изменённый статус: ни второй записи в журнале с
    устаревшим исходным статусом, ни перезаписанной причины, ни лишнего события аудита."""
    scenario = Scenario(import_service, clean_db, tmp_path)

    def prepare(s: Scenario) -> list[Operation]:
        s.applied((2,))
        if mutation == "reopen":
            s.close(FEB)()
            return [s.reopen(FEB, "первое"), s.reopen(FEB, "второе")]
        return [s.close(FEB, "первое"), s.close(FEB, "второе")]

    assert_serializable(scenario, monkeypatch, prepare, pause_in=(periods, f"{mutation}_period"))
    state = snapshot(clean_db)
    assert state["status_log"][-1][3] == "первое"


# --- закрытие против переоткрытия -----------------------------------------------------------

CLOSE_REASON = "закрытие месяца"
REOPEN_REASON = "исправление данных"


@pytest.mark.parametrize("holder", ["close", "reopen"])
def test_close_and_reopen_serialize(
    import_service: ImportService,
    clean_db: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    holder: str,
) -> None:
    """Две разные смены статуса одного открытого периода.

    Исходный статус OPEN выбран потому, что порядки дают разные итоги: «закрыть → переоткрыть»
    проводит период через CLOSED обратно в OPEN, а «переоткрыть → закрыть» начинается с пустой
    операции (период уже открыт) и заканчивается CLOSED. Параметр задаёт, кто держит
    блокировку, поэтому гонка воспроизводит оба порядка — в том числе когда держатель ничего
    не меняет, но всё равно заставляет вторую операцию ждать и действовать по новому статусу.
    """
    scenario = Scenario(import_service, clean_db, tmp_path)

    def prepare(s: Scenario) -> list[Operation]:
        s.applied((2,))
        close, reopen = s.close(FEB, CLOSE_REASON), s.reopen(FEB, REOPEN_REASON)
        return [close, reopen] if holder == "close" else [reopen, close]

    held_first, other_first = assert_serializable(
        scenario, monkeypatch, prepare, pause_in=(periods, f"{holder}_period")
    )
    assert held_first != other_first, "the two orders must be distinguishable"

    state = snapshot(clean_db)
    # Только события смены статуса: дату актуализации того же периода пишет применение
    # загрузки (D156), и к порядку закрытия с переоткрытием она отношения не имеет.
    status_events = ("PERIOD_CLOSED", "PERIOD_REOPENED")
    period_events = [action for action, _ in state["audit"] if action in status_events]
    feb_log = [
        (frm, to, reason) for period, frm, to, reason in state["status_log"] if period == FEB
    ]
    if holder == "close":
        # Закрытие, затем переоткрытие закрытого периода: два реальных перехода и два события.
        assert held_first[0] == ("ok:CLOSED", "ok:OPEN")
        assert state["period_status"] == [(FEB, "OPEN", REOPEN_REASON)]
        assert feb_log[-2:] == [("OPEN", "CLOSED", CLOSE_REASON), ("CLOSED", "OPEN", REOPEN_REASON)]
        assert period_events == ["PERIOD_CLOSED", "PERIOD_REOPENED"]
    else:
        # Переоткрытие открытого периода — пустая операция: ни записи в журнале, ни события
        # аудита, ни новой причины. Закрытие после ожидания закрывает период.
        assert held_first[0] == ("ok:OPEN", "ok:CLOSED")
        assert state["period_status"] == [(FEB, "CLOSED", CLOSE_REASON)]
        assert feb_log[-1] == ("OPEN", "CLOSED", CLOSE_REASON)
        assert all(to != "OPEN" or frm == "NO_DATA" for frm, to, _ in feb_log)
        assert period_events == ["PERIOD_CLOSED"]


# --- взаимоблокировки -----------------------------------------------------------------------


def test_multi_period_operations_do_not_deadlock(
    import_service: ImportService, clean_db: Engine, tmp_path: Path
) -> None:
    """Применение на два месяца и закрытие обоих месяцев одновременно, в разном порядке.

    Все три берут одну блокировку набора до любых блокировок строк, поэтому ни порядок
    месяцев, ни порядок старта не создают цикла ожиданий. Итог обязан совпасть с одним из
    шести последовательных порядков; зависание или обнаруженная PostgreSQL взаимоблокировка —
    провал.
    """
    scenario = Scenario(import_service, clean_db, tmp_path)

    def prepare(s: Scenario) -> list[Operation]:
        s.applied((1, 2))
        return [s.apply(s.validated((1, 2))), s.close(FEB), s.close(JAN)]

    sequential = {_frozen(run_serial(scenario, prepare, order)) for order in permutations(range(3))}

    scenario.reset()
    operations = prepare(scenario)
    start = threading.Barrier(len(operations), timeout=TIMEOUT)
    workers = [
        Worker(f"op-{index}", _after(start, operation))
        for index, operation in enumerate(operations)
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()

    outcomes = tuple(worker.outcome for worker in workers)
    assert "DeadlockDetected" not in outcomes, outcomes
    assert_invariants(clean_db)
    assert _frozen((outcomes, snapshot(clean_db))) in sequential, outcomes


def _after(barrier: threading.Barrier, operation: Operation) -> Operation:
    def started() -> Any:
        barrier.wait()
        return operation()

    return started


def _frozen(result: tuple[tuple[str, ...], dict[str, Any]]) -> tuple[Any, ...]:
    outcomes, state = result
    return (outcomes, tuple((name, tuple(rows)) for name, rows in sorted(state.items())))
