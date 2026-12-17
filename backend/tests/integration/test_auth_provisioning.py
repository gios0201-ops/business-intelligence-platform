"""Заведение пользователей: сервис и CLI `auth-create-user` (этап 8)."""

from typing import Any

import pytest
from sqlalchemy import Engine, text

from app.cli import __main__ as cli
from app.services.auth.errors import ProvisioningError
from app.services.auth.provisioning import provision_user
from tests.integration.auth_helpers import (
    FORBIDDEN_DOMAIN,
    auth_settings,
    create_user,
    email,
)

SETTINGS = auth_settings()


def user_state(engine: Engine, address: str) -> Any:
    with engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT u.user_id, u.full_name, u.is_active, "
                "       array_agg(r.code ORDER BY r.code) FILTER (WHERE r.code IS NOT NULL) roles "
                "FROM app_user u LEFT JOIN user_role ur ON ur.user_id = u.user_id "
                "LEFT JOIN role r ON r.role_id = ur.role_id WHERE u.email = :email "
                "GROUP BY u.user_id"
            ),
            {"email": address},
        ).one_or_none()


def count(engine: Engine, table: str) -> int:
    with engine.connect() as connection:
        return int(connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())


def provisioning_audit(engine: Engine) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [
            tuple(row)
            for row in connection.execute(
                text(
                    "SELECT action, payload FROM audit_log "
                    "WHERE action IN ('USER_CREATED', 'ROLE_GRANTED') ORDER BY id"
                )
            )
        ]


def test_creates_active_user_with_role(auth_db: Engine) -> None:
    result = provision_user(
        auth_db, SETTINGS, email="  New.User@Example.TEST ", role="USER", full_name=" Иван "
    )

    assert (result.email, result.user_created, result.role_granted, result.roles) == (
        "new.user@example.test",
        True,
        True,
        ("USER",),
    )
    state = user_state(auth_db, "new.user@example.test")
    assert (state.full_name, state.is_active, state.roles) == ("Иван", True, ["USER"])
    assert provisioning_audit(auth_db) == [
        ("USER_CREATED", None),
        ("ROLE_GRANTED", {"role": "USER"}),
    ]
    # Заведение не выпускает код и не открывает сессию.
    assert count(auth_db, "auth_otp") == count(auth_db, "user_session") == 0


def test_repeated_provisioning_is_idempotent_and_adds_roles(auth_db: Engine) -> None:
    provision_user(auth_db, SETTINGS, email=email("repeat"), role="USER")

    again = provision_user(auth_db, SETTINGS, email=email("repeat"), role="USER")
    admin = provision_user(auth_db, SETTINGS, email=email("repeat"), role="ADMIN")

    assert (again.user_created, again.role_granted, again.roles) == (False, False, ("USER",))
    assert (admin.user_created, admin.role_granted, admin.roles) == (False, True, ("ADMIN", "USER"))
    assert count(auth_db, "app_user") == 1


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"email": email("outsider", FORBIDDEN_DOMAIN), "role": "USER"}, "AUTH_ALLOWED_DOMAINS"),
        ({"email": "not-an-email", "role": "USER"}, "некорректный email"),
        ({"email": email("role"), "role": "OWNER"}, "роль должна быть"),
        ({"email": email("name"), "role": "USER", "full_name": "   "}, "имя должно быть"),
        ({"email": email("name"), "role": "USER", "full_name": "x" * 201}, "имя должно быть"),
    ],
)
def test_invalid_provisioning_is_rejected_without_changes(
    auth_db: Engine, arguments: dict[str, Any], message: str
) -> None:
    with pytest.raises(ProvisioningError, match=message):
        provision_user(auth_db, SETTINGS, **arguments)

    assert count(auth_db, "app_user") == 0
    assert provisioning_audit(auth_db) == []


def test_inactive_user_is_not_reactivated(auth_db: Engine) -> None:
    create_user(auth_db, email("inactive"), roles=(), active=False)

    with pytest.raises(ProvisioningError, match="неактивен"):
        provision_user(auth_db, SETTINGS, email=email("inactive"), role="ADMIN")

    state = user_state(auth_db, email("inactive"))
    assert (state.is_active, state.roles) == (False, None)


# --- CLI -------------------------------------------------------------------------------------


@pytest.fixture
def cli_env(auth_db: Engine, monkeypatch: pytest.MonkeyPatch) -> Engine:
    monkeypatch.setattr(cli, "get_engine", lambda: auth_db)
    monkeypatch.setattr(cli, "get_settings", lambda: SETTINGS)
    return auth_db


def test_cli_creates_user_and_reports_roles(
    cli_env: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli.main(["auth-create-user", "--email", email("cli"), "--role", "ADMIN"])
    repeated = cli.main(["auth-create-user", "--email", email("cli"), "--role", "ADMIN"])

    output = capsys.readouterr().out
    assert (code, repeated) == (cli.EXIT_OK, cli.EXIT_OK)
    assert "Пользователь создан; роль ADMIN выдана." in output
    assert "Пользователь уже существует; роль ADMIN уже была." in output
    assert user_state(cli_env, email("cli")).roles == ["ADMIN"]
    assert count(cli_env, "auth_otp") == 0


def test_cli_rejects_forbidden_domain(cli_env: Engine, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(
        ["auth-create-user", "--email", email("outsider", FORBIDDEN_DOMAIN), "--role", "USER"]
    )

    assert code == cli.EXIT_FAILED
    assert "домен email не входит в AUTH_ALLOWED_DOMAINS" in capsys.readouterr().out
    assert count(cli_env, "app_user") == 0


def test_cli_accepts_only_known_roles(cli_env: Engine) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["auth-create-user", "--email", email("cli"), "--role", "OWNER"])

    assert exit_info.value.code == cli.EXIT_USAGE
    assert count(cli_env, "app_user") == 0


def test_cli_has_no_password_option() -> None:
    parser = cli.build_parser()
    subparsers = next(action for action in parser._actions if action.dest == "command")
    options = {
        option
        for action in subparsers.choices["auth-create-user"]._actions  # type: ignore[attr-defined]
        for option in action.option_strings
    }

    assert options == {"-h", "--help", "--email", "--role", "--full-name"}
