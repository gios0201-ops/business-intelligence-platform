"""Проверка итогов полного прогона backend: прогон действительно полный.

Подключается из `tests/conftest.py` опцией `--backend-gate` (её передаёт
`scripts/check-backend.sh`). Число тестов не зашито: пусть их станет больше или меньше.
Провалом считается то, что означает «часть backend не проверялась»:

* ни один тест слоя не прошёл — слой не выполнился целиком;
* контрольный тест реальной тестовой БД не прошёл;
* хотя бы один тест пропущен, помечен xfail, упал или завершился ошибкой.

Пропусков в полном прогоне не бывает вовсе: пропуск — это код, который не проверялся.
Условный пропуск («если совпало — пропустить») делал бы саму проверку недетерминированной,
поэтому такие тесты переводятся на управляемые данные, а не вносятся в исключения.

Логика вынесена из conftest в обычный модуль, чтобы её можно было проверить модульными
тестами: гарантия «нет молчаливых пропусков» сама не должна деградировать незаметно.
"""

import json
from collections import Counter
from pathlib import Path
from typing import Any, Final

import pytest

INTEGRATION_DIR: Final = "tests/integration/"
UNIT: Final = "unit"
INTEGRATION: Final = "integration"
LAYERS: Final = (UNIT, INTEGRATION)

# Контрольный тест: выполняет SQL в реальной тестовой БД. Пока он не прошёл, интеграционный
# слой не считается проверенным, сколько бы тестов ни было зелёными.
SENTINEL_NODEID: Final = (
    "tests/integration/test_verification_gate.py::"
    "test_integration_suite_runs_against_isolated_test_database"
)

OUTCOMES: Final = ("passed", "failed", "error", "skipped", "xfailed", "xpassed")
# Итоги, которых в полном прогоне быть не должно ни одного.
FORBIDDEN_OUTCOMES: Final = ("failed", "error", "skipped", "xfailed", "xpassed")


def layer_of(nodeid: str) -> str:
    """Слой теста по каталогу: вручную тесты не размечаются."""
    return INTEGRATION if nodeid.startswith(INTEGRATION_DIR) else UNIT


def skip_reason(report: Any) -> str:
    longrepr = report.longrepr
    reason = longrepr[2] if isinstance(longrepr, tuple) else str(longrepr)
    return reason.removeprefix("Skipped: ").strip()


def outcome_of(report: Any) -> str | None:
    """Итог отчёта pytest; `None` — фаза, которая итог теста не определяет."""
    xfail = hasattr(report, "wasxfail")
    if report.skipped:
        return "xfailed" if xfail else "skipped"
    if report.failed:
        return "failed" if report.when == "call" else "error"
    if report.when == "call":
        return "xpassed" if xfail else "passed"
    return None


class BackendGate:
    """Итоги полного прогона по слоям и проверка, что прогон действительно полный."""

    def __init__(self, report_path: str | None = None) -> None:
        self.report_path = report_path
        self.counts: Counter[tuple[str, str]] = Counter()
        self.skip_reasons: Counter[str] = Counter()
        self.sentinel_passed = False
        self.problems: list[str] = []

    def record(self, report: Any) -> None:
        outcome = outcome_of(report)
        if outcome is None:
            return
        if outcome == "skipped":
            self.skip_reasons[skip_reason(report)] += 1
        if outcome == "passed" and report.nodeid == SENTINEL_NODEID:
            self.sentinel_passed = True
        self.counts[(layer_of(report.nodeid), outcome)] += 1

    def check(self) -> list[str]:
        problems = [
            f"no {layer} tests passed: the {layer} layer did not run"
            for layer in LAYERS
            if self.counts[(layer, "passed")] == 0
        ]
        if not self.sentinel_passed:
            problems.append(f"sentinel test did not pass: {SENTINEL_NODEID}")
        for outcome in FORBIDDEN_OUTCOMES:
            count = sum(self.counts[(layer, outcome)] for layer in LAYERS)
            if count:
                problems.append(f"{outcome}={count}: the full check requires {outcome}=0")
        for reason, count in sorted(self.skip_reasons.items()):
            problems.append(f"skipped ({count}x): {reason}")
        return problems

    def summary(self) -> dict[str, object]:
        layers = {
            layer: {outcome: self.counts[(layer, outcome)] for outcome in OUTCOMES}
            for layer in LAYERS
        }
        total = {outcome: sum(layers[layer][outcome] for layer in LAYERS) for outcome in OUTCOMES}
        return {
            "total": total,
            "layers": layers,
            "skip_reasons": dict(self.skip_reasons),
            "sentinel_passed": self.sentinel_passed,
            "problems": self.problems,
        }

    # --- хуки pytest ------------------------------------------------------------------------

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        self.record(report)

    @pytest.hookimpl(tryfirst=True)
    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        self.problems = self.check()
        if self.report_path:
            Path(self.report_path).write_text(
                json.dumps(self.summary(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        if self.problems and session.exitstatus == pytest.ExitCode.OK:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    def pytest_terminal_summary(self, terminalreporter: Any) -> None:
        terminalreporter.section("backend gate")
        for layer in LAYERS:
            line = "  ".join(f"{o}={self.counts[(layer, o)]}" for o in OUTCOMES)
            terminalreporter.write_line(f"{layer:<12}{line}")
        terminalreporter.write_line(f"skip reasons: {dict(self.skip_reasons) or 'none'}")
        terminalreporter.write_line(f"sentinel passed: {self.sentinel_passed}")
        for problem in self.problems:
            terminalreporter.write_line(f"GATE FAILURE: {problem}", red=True, bold=True)
        if not self.problems:
            terminalreporter.write_line("gate checks: OK", green=True, bold=True)
