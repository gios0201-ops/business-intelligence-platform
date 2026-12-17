"""Явные действия с периодом и их последствия для итога с начала года (фаза 2.1A).

Правила — существующие: закрыть можно только `OPEN`, переоткрыть — только `CLOSED`
(ADR-002); итог с начала года — непрерывная цепочка `CLOSED` от января (D46).
"""

import pytest

from app.services.calculations.period_context import year_periods
from app.services.imports.admin.periods import action_effect
from app.services.imports.application.periods import (
    CLOSED,
    NO_DATA,
    OPEN,
    close_block_reason,
    reopen_block_reason,
)

YEAR = 2026
PERIODS = year_periods(YEAR)
JAN_AUG_CLOSED = {YEAR * 100 + month: CLOSED for month in range(1, 9)}


@pytest.mark.parametrize(
    ("status", "close", "reopen"),
    [
        (OPEN, None, "ALREADY_OPEN"),
        (CLOSED, "ALREADY_CLOSED", None),
        (NO_DATA, "NO_DATA", "NO_DATA"),
    ],
)
def test_block_reasons_follow_explicit_transitions(
    status: str, close: str | None, reopen: str | None
) -> None:
    assert close_block_reason(status) == close
    assert reopen_block_reason(status) == reopen


def test_closing_next_open_month_extends_ytd() -> None:
    statuses = {**JAN_AUG_CLOSED, 202609: OPEN, 202610: OPEN}

    effect = action_effect(statuses, PERIODS, 202609, CLOSED)

    assert effect.chain_before[-1] == 202608
    assert effect.chain_after[-1] == 202609
    assert effect.enters_chain is True
    assert effect.blocking_period is None
    assert effect.leaves_chain == ()


def test_closing_month_after_open_one_does_not_enter_ytd() -> None:
    """Январь–август закрыты, сентябрь и октябрь открыты: закрытие октября итог не меняет."""
    statuses = {**JAN_AUG_CLOSED, 202609: OPEN, 202610: OPEN}

    effect = action_effect(statuses, PERIODS, 202610, CLOSED)

    assert effect.chain_after == effect.chain_before
    assert effect.chain_after[-1] == 202608
    assert effect.enters_chain is False
    assert effect.blocking_period == 202609


def test_closing_gap_month_pulls_later_closed_months_into_ytd() -> None:
    statuses = {**JAN_AUG_CLOSED, 202609: OPEN, 202610: CLOSED}

    effect = action_effect(statuses, PERIODS, 202609, CLOSED)

    assert effect.chain_after[-1] == 202610
    assert effect.enters_chain is True


def test_reopening_middle_month_drops_it_and_later_closed_months() -> None:
    effect = action_effect(JAN_AUG_CLOSED, PERIODS, 202603, OPEN)

    assert effect.chain_after == (202601, 202602)
    assert effect.leaves_chain == (202603, 202604, 202605, 202606, 202607, 202608)
    assert effect.blocking_period is None


def test_reopening_january_empties_ytd() -> None:
    effect = action_effect(JAN_AUG_CLOSED, PERIODS, 202601, OPEN)

    assert effect.chain_after == ()
    assert len(effect.leaves_chain) == 8


def test_reopening_month_outside_chain_changes_nothing() -> None:
    statuses = {**JAN_AUG_CLOSED, 202609: OPEN, 202610: CLOSED}

    effect = action_effect(statuses, PERIODS, 202610, OPEN)

    assert effect.chain_after == effect.chain_before
    assert effect.leaves_chain == ()
