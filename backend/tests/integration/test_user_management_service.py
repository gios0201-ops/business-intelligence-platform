"""Сервис управления пользователями на тестовой БД (этап 10, D73–D76)."""

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, event, text

from app.services.auth.service import AuthPrincipal, AuthService
from app.services.users.errors import (
    CannotModifySelfAccessError,
    EmailDomainNotAllowedError,
    LastActiveAdminRequiredError,
    UserAlreadyExistsError,
    UserNotFoundError,
)
from app.services.users.service import UNSET, ManagedUser, UserChanges, UserManagementService
from tests.integration.auth_helpers import (
    FORBIDDEN_DOMAIN,
    TEST_OTP_SECRET,
    FakeClock,
    auth_settings,
    create_session,
    create_user,
    email,
)

LOCK_WAIT_TIMEOUT_SECONDS = 10


@pytest.fixture
def service(auth_db: Engine, clock: FakeClock) -> UserManagementService:
    return UserManagementService(auth_db, auth_settings(), clock=clock)


@pytest.fixture
def admin(auth_db: Engine) -> int:
    return create_user(auth_db, email("admin"), roles=("ADMIN",), full_name="Главный Администратор")


def principal(user_id: int, address: str, roles: tuple[str, ...] = ("ADMIN",)) -> AuthPrincipal:
    return AuthPrincipal(
        user_id=user_id,
        email=address,
        full_name=None,
        roles=frozenset(roles),
        session_expires_at=FakeClock().now + timedelta(days=3),
    )


def rows(engine: Engine, sql: str, **params: Any) -> list[Any]:
    with engine.connect() as connection:
        return list(connection.execute(text(sql), params).all())


def audit(engine: Engine) -> list[tuple[Any, ...]]:
    return [
        tuple(row)
        for row in rows(
            engine,
            "SELECT action, entity, entity_id, user_id, payload FROM audit_log "
            "WHERE entity = 'app_user' ORDER BY id",
        )
    ]


def roles_of(engine: Engine, user_id: int) -> list[str]:
    return [
        row.code
        for row in rows(
            engine,
            "SELECT r.code FROM user_role ur JOIN role r ON r.role_id = ur.role_id "
            "WHERE ur.user_id = :user_id ORDER BY r.code",
            user_id=user_id,
        )
    ]


def active_admins(engine: Engine) -> int:
    return rows(
        engine,
        "SELECT count(*) AS n FROM app_user u JOIN user_role ur ON ur.user_id = u.user_id "
        "JOIN role r ON r.role_id = ur.role_id WHERE r.code = 'ADMIN' AND u.is_active",
    )[0].n


# --- список --------------------------------------------------------------------------------


def test_list_is_paginated_ordered_and_aggregates_roles(
    auth_db: Engine, service: UserManagementService, admin: int
) -> None:
    for index in range(7):
        create_user(
            auth_db, email(f"user{index:02d}"), roles=("USER", "ADMIN") if index == 3 else ("USER",)
        )
    create_user(auth_db, email("norole"), roles=())

    first = service.list_users(limit=3, offset=0)
    tail = service.list_users(limit=3, offset=9)

    assert first.total == tail.total == 9
    assert [user.email for user in first.items] == [
        email("admin"),
        email("norole"),
        email("user00"),
    ]
    assert first.items[0].roles == ("ADMIN",)
    assert first.items[1].roles == ()
    assert tail.items == ()
    everyone = service.list_users(limit=100, offset=0).items
    assert next(user for user in everyone if user.email == email("user03")).roles == (
        "ADMIN",
        "USER",
    )


def test_list_search_and_active_filter(
    auth_db: Engine, service: UserManagementService, admin: int
) -> None:
    create_user(auth_db, email("ivanov"), full_name="Иван Петров")
    create_user(auth_db, email("sidorova"), full_name="Анна Сидорова", active=False)
    create_user(auth_db, email("percent_user"), full_name="100% match")

    assert [u.email for u in service.list_users(limit=50, offset=0, query="IVANOV").items] == [
        email("ivanov")
    ]
    assert [u.email for u in service.list_users(limit=50, offset=0, query="сидорова").items] == [
        email("sidorova")
    ]
    # `%` и `_` в строке поиска — обычные символы, а не шаблоны LIKE.
    assert [u.email for u in service.list_users(limit=50, offset=0, query="%").items] == [
        email("percent_user")
    ]
    assert service.list_users(limit=50, offset=0, query="i_a").total == 0
    inactive = service.list_users(limit=50, offset=0, active=False)
    assert (inactive.total, inactive.items[0].is_active) == (1, False)
    assert service.list_users(limit=50, offset=0, active=True).total == 3


def test_list_uses_two_queries_in_one_snapshot_without_n_plus_one(
    auth_db: Engine, service: UserManagementService, admin: int
) -> None:
    for index in range(60):
        create_user(auth_db, email(f"bulk{index:02d}"), roles=("USER", "ADMIN"))
    statements: list[str] = []
    transactions: set[int] = set()

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)
        transactions.add(id(connection.get_transaction()))

    event.listen(auth_db, "before_cursor_execute", listener)
    try:
        page = service.list_users(limit=50, offset=0)
    finally:
        event.remove(auth_db, "before_cursor_execute", listener)

    assert len(page.items) == 50
    assert len(statements) == 2
    assert len(transactions) == 1


# --- заведение -------------------------------------------------------------------------------


def test_create_user_with_actor_roles_and_audit(
    auth_db: Engine, service: UserManagementService, admin: int, clock: FakeClock
) -> None:
    actor = principal(admin, email("admin"))

    user = service.create_user(
        actor, email=email("new"), full_name="Новый Пользователь", roles=["USER"]
    )

    assert (user.email, user.full_name, user.is_active, user.roles) == (
        email("new"),
        "Новый Пользователь",
        True,
        ("USER",),
    )
    assert user.created_at == clock.now and user.last_login_at is None
    [stored] = rows(auth_db, "SELECT created_by FROM app_user WHERE user_id = :id", id=user.user_id)
    assert stored.created_by == admin
    assert audit(auth_db) == [
        ("USER_CREATED", "app_user", str(user.user_id), admin, None),
        ("ROLE_GRANTED", "app_user", str(user.user_id), admin, {"role": "USER"}),
    ]
    # Код не выпускается, сессия не открывается.
    assert rows(auth_db, "SELECT otp_id FROM auth_otp") == []
    assert rows(auth_db, "SELECT session_id FROM user_session") == []


def test_create_admin_and_roleless_user(
    auth_db: Engine, service: UserManagementService, admin: int
) -> None:
    actor = principal(admin, email("admin"))

    second_admin = service.create_user(
        actor, email=email("admin2"), full_name=None, roles=["ADMIN", "USER", "ADMIN"]
    )
    roleless = service.create_user(actor, email=email("roleless"), full_name=None, roles=[])

    assert second_admin.roles == ("ADMIN", "USER")
    assert roleless.roles == ()
    assert [row[0] for row in audit(auth_db) if row[2] == str(roleless.user_id)] == ["USER_CREATED"]


def test_duplicate_email_is_conflict_without_changes(
    auth_db: Engine, service: UserManagementService, admin: int
) -> None:
    existing = create_user(auth_db, email("taken"), roles=(), active=False, full_name="Старое имя")

    with pytest.raises(UserAlreadyExistsError):
        service.create_user(
            principal(admin, email("admin")),
            email=email("taken"),
            full_name="Новое",
            roles=["ADMIN"],
        )

    [stored] = rows(
        auth_db, "SELECT full_name, is_active FROM app_user WHERE user_id = :id", id=existing
    )
    assert (stored.full_name, stored.is_active) == ("Старое имя", False)
    assert roles_of(auth_db, existing) == []
    assert audit(auth_db) == []


def test_domain_policy_and_unknown_roles(
    auth_db: Engine, service: UserManagementService, admin: int
) -> None:
    actor = principal(admin, email("admin"))

    with pytest.raises(EmailDomainNotAllowedError):
        service.create_user(
            actor, email=email("outsider", FORBIDDEN_DOMAIN), full_name=None, roles=["USER"]
        )
    with pytest.raises(ValueError, match="unknown roles"):
        service.create_user(actor, email=email("owner"), full_name=None, roles=["OWNER"])
    with pytest.raises(ValueError, match="unknown roles"):
        service.update_user(actor, admin, UserChanges(roles=frozenset({"ADMIN", "OWNER"})))

    assert [row.email for row in rows(auth_db, "SELECT email FROM app_user")] == [email("admin")]
    assert audit(auth_db) == []


# --- изменение -----------------------------------------------------------------------------------


def test_update_name_set_clear_and_noop(
    auth_db: Engine, service: UserManagementService, admin: int
) -> None:
    actor = principal(admin, email("admin"))
    target = create_user(auth_db, email("named"), full_name="Имя")

    renamed = service.update_user(actor, target, UserChanges(full_name="Другое Имя"))
    unchanged = service.update_user(actor, target, UserChanges(full_name="Другое Имя"))
    cleared = service.update_user(actor, target, UserChanges(full_name=None))

    assert (renamed.full_name, unchanged.full_name, cleared.full_name) == (
        "Другое Имя",
        "Другое Имя",
        None,
    )
    assert [row[0] for row in audit(auth_db)] == ["USER_NAME_UPDATED", "USER_NAME_UPDATED"]


def test_roles_add_remove_and_empty_with_audit(
    auth_db: Engine, service: UserManagementService, admin: int
) -> None:
    actor = principal(admin, email("admin"))
    target = create_user(auth_db, email("roles"), roles=("USER",))

    promoted = service.update_user(actor, target, UserChanges(roles=frozenset({"USER", "ADMIN"})))
    demoted = service.update_user(actor, target, UserChanges(roles=frozenset({"ADMIN"})))
    same = service.update_user(actor, target, UserChanges(roles=frozenset({"ADMIN"})))
    emptied = service.update_user(actor, target, UserChanges(roles=frozenset()))

    assert [promoted.roles, demoted.roles, same.roles, emptied.roles] == [
        ("ADMIN", "USER"),
        ("ADMIN",),
        ("ADMIN",),
        (),
    ]
    assert [(row[0], row[3], row[4]) for row in audit(auth_db)] == [
        ("ROLE_GRANTED", admin, {"role": "ADMIN"}),
        ("ROLE_REVOKED", admin, {"role": "USER"}),
        ("ROLE_REVOKED", admin, {"role": "ADMIN"}),
    ]


def test_unknown_user_is_not_found(service: UserManagementService, admin: int) -> None:
    with pytest.raises(UserNotFoundError):
        service.update_user(principal(admin, email("admin")), 999_999, UserChanges(full_name="x"))


def test_deactivation_revokes_all_sessions_and_reactivation_does_not_restore_them(
    auth_db: Engine, service: UserManagementService, admin: int, clock: FakeClock
) -> None:
    actor = principal(admin, email("admin"))
    target = create_user(auth_db, email("leaver"), roles=("USER",))
    tokens = [create_session(auth_db, target, created_at=clock.now) for _ in range(2)]
    create_session(auth_db, target, created_at=clock.now, revoked=True)
    auth = AuthService(
        auth_db, auth_settings(), clock=clock, otp_hmac_secret=TEST_OTP_SECRET.encode()
    )
    assert all(auth.authenticate(token) is not None for token in tokens)

    clock.advance(minutes=1)
    deactivated = service.update_user(actor, target, UserChanges(is_active=False))

    assert deactivated.is_active is False
    assert all(auth.authenticate(token) is None for token in tokens)
    open_sessions = rows(
        auth_db,
        "SELECT session_id FROM user_session WHERE user_id = :id AND revoked_at IS NULL",
        id=target,
    )
    assert open_sessions == []

    reactivated = service.update_user(actor, target, UserChanges(is_active=True))

    assert (reactivated.is_active, reactivated.roles) == (True, ("USER",))
    assert all(auth.authenticate(token) is None for token in tokens)
    assert [(row[0], row[3], row[4]) for row in audit(auth_db)] == [
        ("USER_DEACTIVATED", admin, {"revoked_sessions": 2}),
        ("USER_ACTIVATED", admin, None),
    ]


def test_role_change_applies_to_existing_session_on_next_request(
    auth_db: Engine, service: UserManagementService, admin: int, clock: FakeClock
) -> None:
    actor = principal(admin, email("admin"))
    target = create_user(auth_db, email("promoted"), roles=("USER",))
    token = create_session(auth_db, target, created_at=clock.now)
    auth = AuthService(
        auth_db, auth_settings(), clock=clock, otp_hmac_secret=TEST_OTP_SECRET.encode()
    )

    service.update_user(actor, target, UserChanges(roles=frozenset({"USER", "ADMIN"})))
    promoted = auth.authenticate(token)
    service.update_user(actor, target, UserChanges(roles=frozenset({"USER"})))
    demoted = auth.authenticate(token)

    assert promoted is not None and promoted.roles == frozenset({"USER", "ADMIN"})
    assert demoted is not None and demoted.roles == frozenset({"USER"})


# --- самозащита и последний администратор -----------------------------------------------


def test_admin_cannot_remove_own_access_but_can_rename(
    auth_db: Engine, service: UserManagementService, admin: int
) -> None:
    create_user(auth_db, email("other-admin"), roles=("ADMIN",))
    actor = principal(admin, email("admin"))

    with pytest.raises(CannotModifySelfAccessError):
        service.update_user(actor, admin, UserChanges(is_active=False))
    with pytest.raises(CannotModifySelfAccessError):
        service.update_user(actor, admin, UserChanges(roles=frozenset({"USER"})))
    with pytest.raises(CannotModifySelfAccessError):
        service.update_user(actor, admin, UserChanges(full_name="Новое", roles=frozenset()))

    assert roles_of(auth_db, admin) == ["ADMIN"]
    assert audit(auth_db) == []
    renamed = service.update_user(actor, admin, UserChanges(full_name="Новое Имя"))
    extended = service.update_user(
        actor, admin, UserChanges(is_active=True, roles=frozenset({"ADMIN", "USER"}))
    )
    assert renamed.full_name == "Новое Имя"
    assert extended.roles == ("ADMIN", "USER")


def test_last_active_admin_cannot_be_deactivated_or_demoted(
    auth_db: Engine, service: UserManagementService, admin: int, clock: FakeClock
) -> None:
    """Исполнитель прошёл аутентификацию, а затем сам потерял доступ: инвариант держит систему."""
    last = create_user(auth_db, email("last-admin"), roles=("ADMIN",))
    token = create_session(auth_db, last, created_at=clock.now)
    with auth_db.begin() as connection:
        connection.execute(
            text("UPDATE app_user SET is_active = false WHERE user_id = :id"), {"id": admin}
        )
    stale_actor = principal(admin, email("admin"))

    with pytest.raises(LastActiveAdminRequiredError):
        service.update_user(stale_actor, last, UserChanges(is_active=False))
    with pytest.raises(LastActiveAdminRequiredError):
        service.update_user(
            stale_actor, last, UserChanges(full_name="Имя", roles=frozenset({"USER"}))
        )

    # Транзакция откатилась целиком: ни изменения, ни отзыва сессий, ни аудита.
    [stored] = rows(
        auth_db, "SELECT is_active, full_name FROM app_user WHERE user_id = :id", id=last
    )
    assert (stored.is_active, stored.full_name) == (True, None)
    assert roles_of(auth_db, last) == ["ADMIN"]
    assert (
        rows(auth_db, "SELECT revoked_at FROM user_session WHERE user_id = :id", id=last)[
            0
        ].revoked_at
        is None
    )
    assert audit(auth_db) == []
    assert token


def test_changes_that_keep_an_active_admin_are_allowed(
    auth_db: Engine, service: UserManagementService, admin: int
) -> None:
    actor = principal(admin, email("admin"))
    inactive_admin = create_user(auth_db, email("sleeping-admin"), roles=("ADMIN",), active=False)
    other_admin = create_user(auth_db, email("other-admin"), roles=("ADMIN",))

    service.update_user(actor, inactive_admin, UserChanges(roles=frozenset()))
    service.update_user(actor, other_admin, UserChanges(is_active=False))

    assert active_admins(auth_db) == 1


def run_concurrently(actions: list[Callable[[], ManagedUser]]) -> list[ManagedUser | Exception]:
    barrier = threading.Barrier(len(actions))

    def task(action: Callable[[], ManagedUser]) -> ManagedUser | Exception:
        barrier.wait()
        try:
            return action()
        except (LastActiveAdminRequiredError, CannotModifySelfAccessError) as exc:
            return exc

    with ThreadPoolExecutor(max_workers=len(actions)) as executor:
        return [future.result() for future in [executor.submit(task, action) for action in actions]]


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(UserChanges(is_active=False), id="mutual-deactivation"),
        pytest.param(UserChanges(roles=frozenset({"USER"})), id="mutual-demotion"),
    ],
)
def test_concurrent_mutations_cannot_leave_system_without_admin(
    auth_db: Engine, service: UserManagementService, change: UserChanges
) -> None:
    first = create_user(auth_db, email("admin-a"), roles=("ADMIN",))
    second = create_user(auth_db, email("admin-b"), roles=("ADMIN",))
    actor_a = principal(first, email("admin-a"))
    actor_b = principal(second, email("admin-b"))

    for _ in range(5):
        results = run_concurrently(
            [
                lambda: service.update_user(actor_a, second, change),
                lambda: service.update_user(actor_b, first, change),
            ]
        )
        succeeded = [item for item in results if isinstance(item, ManagedUser)]
        conflicts = [item for item in results if isinstance(item, LastActiveAdminRequiredError)]
        assert (len(succeeded), len(conflicts)) == (1, 1)
        assert active_admins(auth_db) == 1
        # Возвращаем обоих администраторов для следующего повтора.
        with auth_db.begin() as connection:
            connection.execute(text("UPDATE app_user SET is_active = true"))
            connection.execute(
                text(
                    "INSERT INTO user_role (user_id, role_id) SELECT u.user_id, r.role_id "
                    "FROM app_user u CROSS JOIN role r WHERE r.code = 'ADMIN' "
                    "AND u.user_id IN (:a, :b) ON CONFLICT DO NOTHING"
                ),
                {"a": first, "b": second},
            )


def wait_for_lock_waiter(engine: Engine) -> None:
    deadline = time.monotonic() + LOCK_WAIT_TIMEOUT_SECONDS
    with engine.connect() as connection:
        while time.monotonic() < deadline:
            waiting = connection.execute(
                text("SELECT count(*) FROM pg_locks WHERE NOT granted")
            ).scalar_one()
            connection.rollback()
            if waiting:
                return
    raise AssertionError("изменение не ожидало блокировку роли ADMIN")


def test_admin_reducing_change_waits_for_role_lock_and_rechecks_invariant(
    auth_db: Engine, service: UserManagementService
) -> None:
    first = create_user(auth_db, email("admin-a"), roles=("ADMIN",))
    second = create_user(auth_db, email("admin-b"), roles=("ADMIN",))

    with auth_db.connect() as blocker, ThreadPoolExecutor(max_workers=1) as executor:
        transaction = blocker.begin()
        blocker.execute(text("SELECT role_id FROM role WHERE code = 'ADMIN' FOR NO KEY UPDATE"))
        future = executor.submit(
            service.update_user,
            principal(first, email("admin-a")),
            second,
            UserChanges(is_active=False),
        )
        wait_for_lock_waiter(auth_db)
        # Параллельная транзакция успела отключить первого администратора.
        blocker.execute(
            text("UPDATE app_user SET is_active = false WHERE user_id = :id"), {"id": first}
        )
        transaction.commit()

        with pytest.raises(LastActiveAdminRequiredError):
            future.result(timeout=LOCK_WAIT_TIMEOUT_SECONDS)

    assert rows(auth_db, "SELECT is_active FROM app_user WHERE user_id = :id", id=second)[
        0
    ].is_active


def test_unset_marker_is_distinct_from_none() -> None:
    assert UserChanges().full_name is UNSET
    assert UserChanges(full_name=None).full_name is None
