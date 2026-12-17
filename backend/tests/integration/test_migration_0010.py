"""Миграция 0010: явное аннулирование одноразового кода (D61)."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, Engine, inspect

from alembic import command
from tests.integration.auth_helpers import delete_auth_data
from tests.integration.conftest import run_alembic
from tests.integration.helpers import CHECK_VIOLATION, assert_violation, execute, scalar

INSERT_OTP = (
    "INSERT INTO auth_otp (email, code_hash, created_at, expires_at, consumed_at, invalidated_at) "
    "VALUES ('user@example.test', 'v1$00$00', now(), now() + interval '10 minutes', "
    "        :consumed_at, :invalidated_at)"
)


def otp_columns(engine: Engine) -> dict[str, dict[str, object]]:
    return {column["name"]: column for column in inspect(engine).get_columns("auth_otp")}


def otp_checks(engine: Engine) -> set[str]:
    return {check["name"] for check in inspect(engine).get_check_constraints("auth_otp")}


@pytest.fixture
def empty_auth(migrated: Engine) -> Iterator[Engine]:
    delete_auth_data(migrated)
    yield migrated
    run_alembic(migrated, command.upgrade, "head")
    delete_auth_data(migrated)


def test_invalidated_at_is_nullable_timestamptz(migrated: Engine) -> None:
    column = otp_columns(migrated)["invalidated_at"]

    assert column["nullable"] is True
    assert str(column["type"]) == "TIMESTAMP"
    assert getattr(column["type"], "timezone", False) is True
    assert "ck_auth_otp_single_terminal_state" in otp_checks(migrated)


@pytest.mark.parametrize(
    ("consumed", "invalidated"),
    [(False, False), (True, False), (False, True)],
)
def test_code_has_at_most_one_terminal_state(
    conn: Connection, consumed: bool, invalidated: bool
) -> None:
    execute(
        conn,
        INSERT_OTP,
        consumed_at="2026-09-14T09:00:00+00:00" if consumed else None,
        invalidated_at="2026-09-14T09:00:00+00:00" if invalidated else None,
    )

    assert scalar(conn, "SELECT count(*) FROM auth_otp") == 1


def test_consumed_and_invalidated_together_are_rejected(conn: Connection) -> None:
    assert_violation(
        conn,
        CHECK_VIOLATION,
        INSERT_OTP,
        consumed_at="2026-09-14T09:00:00+00:00",
        invalidated_at="2026-09-14T09:01:00+00:00",
    )


def test_downgrade_to_0009_and_upgrade_back(empty_auth: Engine) -> None:
    run_alembic(empty_auth, command.downgrade, "0009")

    assert "invalidated_at" not in otp_columns(empty_auth)
    assert "ck_auth_otp_single_terminal_state" not in otp_checks(empty_auth)
    assert {"consumed_at", "attempts", "code_hash"} <= otp_columns(empty_auth).keys()

    run_alembic(empty_auth, command.upgrade, "0010")

    assert "invalidated_at" in otp_columns(empty_auth)
    assert "ck_auth_otp_single_terminal_state" in otp_checks(empty_auth)
