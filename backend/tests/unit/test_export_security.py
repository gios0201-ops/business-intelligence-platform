"""Тесты безопасности модуля экспорта в Excel (CWE-1236 / Formula Injection)."""

from decimal import Decimal

import openpyxl

from app.services.calculations.export import _sanitize_formula_value, _write


def test_sanitize_formula_value_neutralizes_dangerous_prefixes() -> None:
    """Значения, начинающиеся с =, +, -, @, |, \\t, \\r, должны экранироваться апострофом."""
    assert _sanitize_formula_value("=1+1") == "'=1+1"
    assert _sanitize_formula_value("=cmd|' /C calc'!A0") == "'=cmd|' /C calc'!A0"
    assert _sanitize_formula_value("+SUM(A1:A10)") == "'+SUM(A1:A10)"
    assert _sanitize_formula_value("-2+3") == "'-2+3"
    assert _sanitize_formula_value("@SUM(B1:B2)") == "'@SUM(B1:B2)"
    assert _sanitize_formula_value("|ping") == "'|ping"
    assert _sanitize_formula_value("\tmalicious") == "'\tmalicious"
    assert _sanitize_formula_value("\rmalicious") == "'\rmalicious"


def test_sanitize_formula_value_preserves_safe_strings_and_dashes() -> None:
    """Безопасные строки и стандартные разделители (—, -, –) не искажаются."""
    assert _sanitize_formula_value("Normal text") == "Normal text"
    assert _sanitize_formula_value("—") == "—"
    assert _sanitize_formula_value("-") == "-"
    assert _sanitize_formula_value("–") == "–"
    assert _sanitize_formula_value("") == ""
    assert _sanitize_formula_value(None) is None
    assert _sanitize_formula_value(Decimal("100.50")) == Decimal("100.50")
    assert _sanitize_formula_value(123) == 123


def test_write_applies_formula_sanitization_to_cells() -> None:
    """Функция _write должна нейтрализовать формулы при записи строк в лист."""
    wb = openpyxl.Workbook()
    ws = wb.active
    values = ["=cmd|' /C calc'!A0", "+100", Decimal("42.00"), "Safe Description"]
    formats = [None, None, "#,##0.00", None]

    _write(ws, 1, values, formats=formats)

    assert ws.cell(row=1, column=1).value == "'=cmd|' /C calc'!A0"
    assert ws.cell(row=1, column=2).value == "'+100"
    assert ws.cell(row=1, column=3).value == Decimal("42.00")
    assert ws.cell(row=1, column=4).value == "Safe Description"
