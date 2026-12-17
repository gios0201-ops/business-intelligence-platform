"""Логика полной проверки: неполный прогон не должен выглядеть успешным.

Отчёты pytest здесь синтетические — проверяется решение gate, а не сам pytest.
"""

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.verification_gate import (
    FORBIDDEN_OUTCOMES,
    INTEGRATION,
    SENTINEL_NODEID,
    UNIT,
    BackendGate,
    layer_of,
    outcome_of,
)

TESTS_DIR = Path(__file__).resolve().parents[1]

UNIT_TEST = "tests/unit/test_money.py::test_rounding"
ROOT_TEST = "tests/test_health.py::test_health_returns_ok"
INTEGRATION_TEST = "tests/integration/test_import_apply.py::test_apply"


def report(nodeid: str, outcome: str, *, when: str = "call", **extra: object) -> SimpleNamespace:
    return SimpleNamespace(
        nodeid=nodeid,
        when=when,
        skipped=outcome == "skipped",
        failed=outcome == "failed",
        longrepr=extra.pop("longrepr", None),
        **extra,
    )


def skipped(nodeid: str, reason: str) -> SimpleNamespace:
    return report(nodeid, "skipped", when="setup", longrepr=("file.py", 1, f"Skipped: {reason}"))


def full_run() -> BackendGate:
    gate = BackendGate()
    for nodeid in (UNIT_TEST, ROOT_TEST, INTEGRATION_TEST, SENTINEL_NODEID):
        gate.record(report(nodeid, "passed"))
    return gate


def test_layer_is_taken_from_the_directory() -> None:
    assert layer_of(UNIT_TEST) == UNIT
    assert layer_of(ROOT_TEST) == UNIT
    assert layer_of(INTEGRATION_TEST) == INTEGRATION


def test_complete_run_passes_the_gate() -> None:
    assert full_run().check() == []


def test_silently_skipped_integration_layer_fails_the_gate() -> None:
    """Исходный дефект: 528 passed / 535 skipped выглядело как успешная проверка."""
    gate = BackendGate()
    gate.record(report(UNIT_TEST, "passed"))
    gate.record(skipped(INTEGRATION_TEST, "Integration tests require APP_ENV=test"))
    gate.record(skipped(SENTINEL_NODEID, "Integration tests require APP_ENV=test"))

    problems = gate.check()

    assert "no integration tests passed: the integration layer did not run" in problems
    assert f"sentinel test did not pass: {SENTINEL_NODEID}" in problems
    assert "skipped=2: the full check requires skipped=0" in problems


def test_zero_integration_tests_fail_the_gate() -> None:
    """Интеграционный слой не собран вовсе — например, каталог перестал попадать в прогон."""
    gate = BackendGate()
    gate.record(report(UNIT_TEST, "passed"))
    problems = gate.check()
    assert "no integration tests passed: the integration layer did not run" in problems
    assert f"sentinel test did not pass: {SENTINEL_NODEID}" in problems


def test_zero_unit_tests_fail_the_gate() -> None:
    gate = BackendGate()
    gate.record(report(INTEGRATION_TEST, "passed"))
    gate.record(report(SENTINEL_NODEID, "passed"))
    assert gate.check() == ["no unit tests passed: the unit layer did not run"]


def test_missing_sentinel_fails_even_if_other_integration_tests_passed() -> None:
    gate = BackendGate()
    gate.record(report(UNIT_TEST, "passed"))
    gate.record(report(INTEGRATION_TEST, "passed"))
    assert gate.check() == [f"sentinel test did not pass: {SENTINEL_NODEID}"]


def test_any_skip_fails_the_gate_whatever_the_reason() -> None:
    """Допустимых причин пропуска нет: списка исключений больше не существует."""
    gate = full_run()
    gate.record(skipped(INTEGRATION_TEST, "совпали случайные коды"))
    assert gate.check() == [
        "skipped=1: the full check requires skipped=0",
        "skipped (1x): совпали случайные коды",
    ]


@pytest.mark.parametrize("outcome", ["failed", "error", "xfailed", "xpassed"])
def test_every_forbidden_outcome_fails_the_gate(outcome: str) -> None:
    gate = full_run()
    phase = "setup" if outcome == "error" else "call"
    base = {"error": "failed", "xfailed": "skipped", "xpassed": "passed"}.get(outcome, outcome)
    extra = {"wasxfail": "known"} if outcome.startswith("x") else {}
    gate.record(report(UNIT_TEST, base, when=phase, **extra))
    assert gate.check() == [f"{outcome}=1: the full check requires {outcome}=0"]


def test_forbidden_outcomes_cover_everything_but_passed() -> None:
    assert set(FORBIDDEN_OUTCOMES) == {"failed", "error", "skipped", "xfailed", "xpassed"}


def test_outcomes_are_classified_per_phase() -> None:
    assert outcome_of(report(UNIT_TEST, "passed")) == "passed"
    assert outcome_of(report(UNIT_TEST, "passed", when="setup")) is None
    assert outcome_of(report(UNIT_TEST, "failed")) == "failed"
    assert outcome_of(report(UNIT_TEST, "failed", when="setup")) == "error"
    assert outcome_of(report(UNIT_TEST, "skipped", wasxfail="known")) == "xfailed"
    assert outcome_of(report(UNIT_TEST, "passed", wasxfail="known")) == "xpassed"


def _skip_constructs(tree: ast.AST) -> list[int]:
    """Строки с вызовом `pytest.skip/importorskip/xfail` или маркером `pytest.mark.skip*/xfail`."""
    found = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "pytest"
            and node.func.attr in {"skip", "importorskip", "xfail"}
        ):
            found.append(node.lineno)
        if (
            isinstance(node, ast.Attribute)
            and node.attr in {"skip", "skipif", "xfail"}
            and isinstance(node.value, ast.Attribute)
            and node.value.attr == "mark"
        ):
            found.append(node.lineno)
    return found


def test_skip_detector_finds_every_construct() -> None:
    """Без этой проверки сломанный детектор молча возвращал бы пустой список."""
    source = """
import pytest

@pytest.mark.skip(reason="a")
def a(): ...

@pytest.mark.skipif(True, reason="b")
def b(): ...

@pytest.mark.xfail
def c(): ...

def d():
    pytest.skip("d")
    pytest.importorskip("e")
    pytest.xfail("f")

params = [pytest.param(1, marks=pytest.mark.skip)]

def allowed():
    assert pytest.skip.Exception is not None
    pytest.fail("not a skip")
"""
    assert sorted(_skip_constructs(ast.parse(source))) == [4, 7, 10, 14, 15, 16, 18]


def test_backend_tests_contain_no_conditional_skips() -> None:
    """Редкий условный пропуск полная проверка ловит, только когда он сработал, — то есть
    однажды на миллион прогонов. Поэтому запрет проверяется по исходникам, а не по итогам.

    Так появились и были убраны `pytest.skip("совпали случайные коды")` в тестах входа.
    """
    offenders = [
        f"{path.relative_to(TESTS_DIR.parent)}:{line}"
        for path in sorted(TESTS_DIR.rglob("*.py"))
        for line in _skip_constructs(ast.parse(path.read_text(encoding="utf-8")))
    ]
    assert offenders == []
