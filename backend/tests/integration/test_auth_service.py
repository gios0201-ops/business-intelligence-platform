"""Сервис входа на тестовой БД: коды, лимиты, сессии, аудит и конкурентность (этап 8).

Время — `FakeClock`: истечение кода и сессии проверяется переводом часов, без ожиданий.
"""

import hashlib
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import IntegrityError

from app.services.auth import service as auth_service_module
from app.services.auth.errors import InvalidOrExpiredCodeError
from app.services.auth.service import AuthService, LoginResult
from app.services.auth.tokens import OTP_HMAC_CONTEXT
from tests.integration.auth_helpers import (
    FORBIDDEN_DOMAIN,
    OTHER_ALLOWED_DOMAIN,
    TEST_OTP_SECRET,
    FakeClock,
    auth_settings,
    create_user,
    email,
    set_user_active,
)

ALICE = email("alice")
LOCK_WAIT_TIMEOUT_SECONDS = 10


def make_service(engine: Engine, clock: FakeClock, **settings: object) -> AuthService:
    return AuthService(
        engine,
        auth_settings(**settings),
        clock=clock,
        otp_hmac_secret=TEST_OTP_SECRET.encode(),
    )


@pytest.fixture
def service(auth_db: Engine, clock: FakeClock) -> AuthService:
    return make_service(auth_db, clock)


@pytest.fixture
def alice(auth_db: Engine) -> int:
    return create_user(auth_db, ALICE, roles=("USER",), full_name="Alice Example")


def rows(engine: Engine, sql: str, **params: Any) -> list[Any]:
    with engine.connect() as connection:
        return list(connection.execute(text(sql), params).all())


def otps(engine: Engine, address: str = ALICE) -> list[Any]:
    return rows(
        engine,
        "SELECT otp_id, code_hash, created_at, expires_at, attempts, consumed_at, invalidated_at "
        "FROM auth_otp WHERE email = :email ORDER BY otp_id",
        email=address,
    )


def audit(engine: Engine) -> list[Any]:
    return rows(
        engine, "SELECT action, entity, entity_id, user_id, payload FROM audit_log ORDER BY id"
    )


def login(service: AuthService, address: str = ALICE) -> LoginResult:
    pending = service.request_code(address)
    assert pending is not None
    return service.verify_code(address, pending.code)


# --- выпуск кода ---------------------------------------------------------------------------


def test_active_user_gets_code_stored_only_as_hmac(
    auth_db: Engine, service: AuthService, clock: FakeClock, alice: int
) -> None:
    pending = service.request_code(ALICE)

    assert pending is not None
    assert pending.email == ALICE
    assert pending.expires_in == timedelta(seconds=600)
    [otp] = otps(auth_db)
    assert otp.created_at == clock.now
    assert otp.expires_at == clock.now + timedelta(seconds=600)
    assert (otp.attempts, otp.consumed_at, otp.invalidated_at) == (0, None, None)
    assert otp.code_hash.startswith("v1$")
    assert pending.code not in otp.code_hash
    assert otp.code_hash != hashlib.sha256(pending.code.encode()).hexdigest()
    assert OTP_HMAC_CONTEXT.decode() not in otp.code_hash
    [record] = audit(auth_db)
    assert (record.action, record.entity, record.user_id, record.payload) == (
        "OTP_REQUESTED",
        "app_user",
        alice,
        None,
    )


@pytest.mark.parametrize(
    "case", ["unknown", "unknown_other_domain", "inactive", "forbidden_domain"]
)
def test_code_is_not_issued_without_eligible_user(
    auth_db: Engine, service: AuthService, case: str
) -> None:
    address = {
        "unknown": email("nobody"),
        "inactive": email("inactive"),
        "forbidden_domain": email("outsider", FORBIDDEN_DOMAIN),
        "unknown_other_domain": email("ghost", OTHER_ALLOWED_DOMAIN),
    }[case]
    if case == "inactive":
        create_user(auth_db, address, active=False)
    if case == "forbidden_domain":
        # Пользователь есть и активен, но домен не разрешён: код не выпускается.
        create_user(auth_db, address)

    assert service.request_code(address) is None
    assert rows(auth_db, "SELECT otp_id FROM auth_otp") == []
    assert audit(auth_db) == []


def test_user_without_roles_still_gets_code(auth_db: Engine, service: AuthService) -> None:
    """Роль проверяется при доступе к данным (403), а не при входе."""
    create_user(auth_db, email("norole"), roles=())

    assert service.request_code(email("norole")) is not None


def test_resend_cooldown_is_enforced_from_database(
    auth_db: Engine, service: AuthService, clock: FakeClock, alice: int
) -> None:
    first = service.request_code(ALICE)
    clock.advance(seconds=59)
    assert service.request_code(ALICE) is None
    assert len(otps(auth_db)) == 1

    clock.advance(seconds=1)
    second = service.request_code(ALICE)

    assert first is not None and second is not None
    old, new = otps(auth_db)
    assert old.invalidated_at == clock.now, "новый код аннулирует прежний"
    assert (new.invalidated_at, new.consumed_at) == (None, None)


def test_cooldown_survives_service_restart(auth_db: Engine, clock: FakeClock, alice: int) -> None:
    assert make_service(auth_db, clock).request_code(ALICE) is not None
    clock.advance(seconds=30)

    assert make_service(auth_db, clock).request_code(ALICE) is None


def test_hourly_request_limit(
    auth_db: Engine, service: AuthService, clock: FakeClock, alice: int
) -> None:
    started = clock.now
    for _ in range(5):
        assert service.request_code(ALICE) is not None
        clock.advance(seconds=61)

    assert service.request_code(ALICE) is None
    assert len(otps(auth_db)) == 5

    clock.now = started + timedelta(hours=1, seconds=1)
    assert service.request_code(ALICE) is not None


# --- проверка кода -----------------------------------------------------------------------


def test_successful_login_consumes_code_and_opens_fixed_session(
    auth_db: Engine, service: AuthService, clock: FakeClock, alice: int
) -> None:
    pending = service.request_code(ALICE)
    assert pending is not None
    clock.advance(seconds=30)

    result = service.verify_code(ALICE, pending.code, user_agent="pytest-agent")

    principal = result.principal
    assert (principal.user_id, principal.email, principal.full_name) == (
        alice,
        ALICE,
        "Alice Example",
    )
    assert principal.roles == frozenset({"USER"})
    assert principal.session_expires_at == clock.now + timedelta(days=3)
    [otp] = otps(auth_db)
    assert otp.consumed_at == clock.now and otp.invalidated_at is None
    [session] = rows(
        auth_db,
        "SELECT user_id, token_hash, auth_method, created_at, expires_at, last_seen_at, "
        "user_agent, ip, revoked_at FROM user_session",
    )
    assert session.token_hash == hashlib.sha256(result.session_token.encode()).hexdigest()
    assert result.session_token not in session.token_hash
    assert (session.user_id, session.auth_method, session.user_agent) == (
        alice,
        "OTP",
        "pytest-agent",
    )
    assert (session.created_at, session.expires_at) == (clock.now, clock.now + timedelta(days=3))
    assert (session.last_seen_at, session.ip, session.revoked_at) == (None, None, None)
    [last_login] = rows(auth_db, "SELECT last_login_at FROM app_user WHERE user_id = :id", id=alice)
    assert last_login.last_login_at == clock.now
    assert [record.action for record in audit(auth_db)] == ["OTP_REQUESTED", "LOGIN_SUCCESS"]


def test_code_cannot_be_used_twice(service: AuthService, alice: int) -> None:
    pending = service.request_code(ALICE)
    assert pending is not None
    service.verify_code(ALICE, pending.code)

    with pytest.raises(InvalidOrExpiredCodeError):
        service.verify_code(ALICE, pending.code)


def use_codes(monkeypatch: pytest.MonkeyPatch, *codes: str) -> None:
    """Коды входа по порядку вместо случайных.

    Проверки «старый код больше не действует» и «код привязан к адресу» осмысленны только
    для разных кодов. Раньше при совпадении двух случайных кодов (10⁻⁶) тест пропускался;
    пропуск делал полную проверку backend недетерминированной. Генератор в приложении не
    меняется — подменяется только в тесте, в том модуле, где сервис его вызывает.
    """
    sequence = iter(codes)
    monkeypatch.setattr(auth_service_module, "generate_otp", lambda: next(sequence))


def test_new_code_invalidates_previous(
    service: AuthService, clock: FakeClock, alice: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_codes(monkeypatch, "111111", "222222")
    first = service.request_code(ALICE)
    clock.advance(seconds=61)
    second = service.request_code(ALICE)
    assert first is not None and second is not None
    assert (first.code, second.code) == ("111111", "222222")

    with pytest.raises(InvalidOrExpiredCodeError):
        service.verify_code(ALICE, first.code)
    assert service.verify_code(ALICE, second.code).principal.email == ALICE


@pytest.mark.parametrize("elapsed", [600, 601, 3600])
def test_expired_code_is_rejected(
    service: AuthService, clock: FakeClock, alice: int, elapsed: int
) -> None:
    pending = service.request_code(ALICE)
    assert pending is not None
    clock.advance(seconds=elapsed)

    with pytest.raises(InvalidOrExpiredCodeError):
        service.verify_code(ALICE, pending.code)


def test_code_is_valid_until_the_last_second(
    service: AuthService, clock: FakeClock, alice: int
) -> None:
    pending = service.request_code(ALICE)
    assert pending is not None
    clock.advance(seconds=599)

    assert service.verify_code(ALICE, pending.code).principal.user_id == alice


def wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


def test_wrong_attempts_are_counted_and_exhaust_the_code(
    auth_db: Engine, service: AuthService, clock: FakeClock, alice: int
) -> None:
    pending = service.request_code(ALICE)
    assert pending is not None

    for attempt in range(1, 6):
        with pytest.raises(InvalidOrExpiredCodeError):
            service.verify_code(ALICE, wrong(pending.code))
        assert otps(auth_db)[0].attempts == attempt

    [otp] = otps(auth_db)
    assert otp.invalidated_at == clock.now and otp.consumed_at is None
    with pytest.raises(InvalidOrExpiredCodeError):
        service.verify_code(ALICE, pending.code)
    assert rows(auth_db, "SELECT session_id FROM user_session") == []
    failures = [record for record in audit(auth_db) if record.action == "LOGIN_FAILED"]
    assert [record.payload["reason"] for record in failures] == [
        *["wrong_code"] * 5,
        "no_active_code",
    ]


def test_correct_code_after_four_mistakes_succeeds(service: AuthService, alice: int) -> None:
    pending = service.request_code(ALICE)
    assert pending is not None
    for _ in range(4):
        with pytest.raises(InvalidOrExpiredCodeError):
            service.verify_code(ALICE, wrong(pending.code))

    assert service.verify_code(ALICE, pending.code).principal.user_id == alice


def test_unknown_email_is_rejected_without_audit(auth_db: Engine, service: AuthService) -> None:
    with pytest.raises(InvalidOrExpiredCodeError):
        service.verify_code(email("nobody"), "123456")

    assert audit(auth_db) == []


def test_user_deactivated_after_issue_cannot_login(
    auth_db: Engine, service: AuthService, alice: int
) -> None:
    pending = service.request_code(ALICE)
    assert pending is not None
    set_user_active(auth_db, alice, False)

    with pytest.raises(InvalidOrExpiredCodeError):
        service.verify_code(ALICE, pending.code)
    assert rows(auth_db, "SELECT session_id FROM user_session") == []


def test_domain_removed_from_allow_list_cannot_login(auth_db: Engine, clock: FakeClock) -> None:
    address = email("partner", OTHER_ALLOWED_DOMAIN)
    create_user(auth_db, address)
    pending = make_service(auth_db, clock).request_code(address)
    assert pending is not None

    narrowed = make_service(auth_db, clock, auth_allowed_domains="example.test")

    with pytest.raises(InvalidOrExpiredCodeError):
        narrowed.verify_code(address, pending.code)
    assert narrowed.request_code(address) is None


def test_code_is_bound_to_email(
    auth_db: Engine, service: AuthService, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_user(auth_db, ALICE)
    create_user(auth_db, email("bob"))
    use_codes(monkeypatch, "111111", "222222")
    pending = service.request_code(ALICE)
    other = service.request_code(email("bob"))
    assert pending is not None and other is not None
    assert (pending.code, other.code) == ("111111", "222222")

    with pytest.raises(InvalidOrExpiredCodeError):
        service.verify_code(email("bob"), pending.code)


# --- сессии ----------------------------------------------------------------------------------


def test_authenticate_returns_principal_with_roles(auth_db: Engine, clock: FakeClock) -> None:
    create_user(auth_db, email("admin"), roles=("ADMIN", "USER"))
    service = make_service(auth_db, clock)
    result = login(service, email("admin"))

    principal = service.authenticate(result.session_token)

    assert principal == result.principal
    assert principal is not None and principal.roles == frozenset({"ADMIN", "USER"})


def test_user_without_roles_authenticates_with_empty_roles(
    auth_db: Engine, service: AuthService
) -> None:
    create_user(auth_db, email("norole"), roles=())

    principal = service.authenticate(login(service, email("norole")).session_token)

    assert principal is not None and principal.roles == frozenset()


def test_session_expiry_is_fixed_and_not_sliding(
    auth_db: Engine, service: AuthService, clock: FakeClock, alice: int
) -> None:
    token = login(service, ALICE).session_token
    expires_at = clock.now + timedelta(days=3)

    for _ in range(3):
        clock.advance(days=0.9)
        principal = service.authenticate(token)
        assert principal is not None and principal.session_expires_at == expires_at

    [session] = rows(auth_db, "SELECT expires_at, last_seen_at FROM user_session")
    assert (session.expires_at, session.last_seen_at) == (expires_at, None)
    clock.now = expires_at - timedelta(seconds=1)
    assert service.authenticate(token) is not None
    clock.now = expires_at
    assert service.authenticate(token) is None


def test_authenticate_is_one_read_only_query(
    auth_db: Engine, service: AuthService, alice: int
) -> None:
    token = login(service, ALICE).session_token
    statements: list[str] = []

    def listener(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    event.listen(auth_db, "before_cursor_execute", listener)
    try:
        assert service.authenticate(token) is not None
    finally:
        event.remove(auth_db, "before_cursor_execute", listener)

    assert len(statements) == 1
    assert statements[0].lstrip().upper().startswith("SELECT")


@pytest.mark.parametrize("token", ["", "garbage", "a" * 43, "é" * 43])
def test_unknown_or_malformed_token_is_not_authenticated(
    service: AuthService, alice: int, token: str
) -> None:
    login(service, ALICE)

    assert service.authenticate(token) is None
    service.logout(token)


def test_inactive_user_session_is_rejected(
    auth_db: Engine, service: AuthService, alice: int
) -> None:
    token = login(service, ALICE).session_token
    set_user_active(auth_db, alice, False)

    assert service.authenticate(token) is None


def test_session_of_disallowed_domain_is_rejected(auth_db: Engine, clock: FakeClock) -> None:
    address = email("partner", OTHER_ALLOWED_DOMAIN)
    create_user(auth_db, address)
    token = login(make_service(auth_db, clock), address).session_token

    narrowed = make_service(auth_db, clock, auth_allowed_domains="example.test")

    assert narrowed.authenticate(token) is None


def test_logout_revokes_session_and_is_idempotent(
    auth_db: Engine, service: AuthService, clock: FakeClock, alice: int
) -> None:
    token = login(service, ALICE).session_token
    clock.advance(minutes=5)

    service.logout(token)
    service.logout(token)

    assert service.authenticate(token) is None
    [session] = rows(auth_db, "SELECT revoked_at FROM user_session")
    assert session.revoked_at == clock.now
    actions = [record.action for record in audit(auth_db)]
    assert actions == ["OTP_REQUESTED", "LOGIN_SUCCESS", "LOGOUT"]


def test_separate_logins_have_independent_sessions(
    service: AuthService, clock: FakeClock, alice: int
) -> None:
    first = login(service, ALICE).session_token
    clock.advance(seconds=61)
    second = login(service, ALICE).session_token

    service.logout(first)

    assert service.authenticate(first) is None
    assert service.authenticate(second) is not None


def test_audit_never_contains_codes_tokens_or_hashes(
    auth_db: Engine, service: AuthService, alice: int
) -> None:
    pending = service.request_code(ALICE)
    assert pending is not None
    with pytest.raises(InvalidOrExpiredCodeError):
        service.verify_code(ALICE, wrong(pending.code))
    result = service.verify_code(ALICE, pending.code)
    service.logout(result.session_token)

    dump = " ".join(str(tuple(record)) for record in audit(auth_db))
    [otp] = otps(auth_db)
    for secret in (
        pending.code,
        wrong(pending.code),
        result.session_token,
        hashlib.sha256(result.session_token.encode()).hexdigest(),
        otp.code_hash,
        TEST_OTP_SECRET,
        ALICE,
    ):
        assert secret not in dump


def test_logs_contain_only_masked_emails(
    service: AuthService, alice: int, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="app.services.auth")
    pending = service.request_code(ALICE)
    assert pending is not None
    assert service.request_code(email("nobody")) is None
    with pytest.raises(InvalidOrExpiredCodeError):
        service.verify_code(ALICE, wrong(pending.code))
    result = service.verify_code(ALICE, pending.code)
    service.logout(result.session_token)

    messages = [record.getMessage() for record in caplog.records]
    assert "OTP issued for a***@example.test" in messages
    assert "OTP request ignored for n***@example.test: no active user" in messages
    assert "Login succeeded for a***@example.test" in messages
    log_text = "\n".join(messages)
    for secret in (
        ALICE,
        email("nobody"),
        pending.code,
        wrong(pending.code),
        result.session_token,
        TEST_OTP_SECRET,
    ):
        assert secret not in log_text


# --- конкурентность ------------------------------------------------------------------------


def run_concurrently(count: int, action: Callable[[], Any]) -> list[Any]:
    barrier = threading.Barrier(count)

    def task() -> Any:
        barrier.wait()
        try:
            return action()
        except InvalidOrExpiredCodeError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=count) as executor:
        return [future.result() for future in [executor.submit(task) for _ in range(count)]]


def test_concurrent_verification_opens_exactly_one_session(
    auth_db: Engine, service: AuthService, alice: int
) -> None:
    pending = service.request_code(ALICE)
    assert pending is not None

    results = run_concurrently(8, lambda: service.verify_code(ALICE, pending.code))

    assert len([item for item in results if isinstance(item, LoginResult)]) == 1
    assert len([item for item in results if isinstance(item, InvalidOrExpiredCodeError)]) == 7
    assert len(rows(auth_db, "SELECT session_id FROM user_session")) == 1
    [otp] = otps(auth_db)
    assert otp.consumed_at is not None and otp.attempts == 0


def test_concurrent_code_requests_issue_one_code(
    auth_db: Engine, service: AuthService, alice: int
) -> None:
    results = run_concurrently(6, lambda: service.request_code(ALICE))

    assert len([item for item in results if item is not None]) == 1
    assert len(otps(auth_db)) == 1


def wait_for_lock_waiter(engine: Engine) -> None:
    """Ждёт, пока другая транзакция встанет в ожидание блокировки строки (без sleep)."""
    deadline = time.monotonic() + LOCK_WAIT_TIMEOUT_SECONDS
    with engine.connect() as connection:
        while time.monotonic() < deadline:
            waiting = connection.execute(
                text("SELECT count(*) FROM pg_locks WHERE NOT granted")
            ).scalar_one()
            connection.rollback()
            if waiting:
                return
    raise AssertionError("проверка кода не ожидала блокировку строки auth_otp")


def test_verification_waits_for_row_lock_and_rechecks_code_state(
    auth_db: Engine, service: AuthService, clock: FakeClock, alice: int
) -> None:
    """Параллельная транзакция уже использует код: ожидающая проверка его не принимает."""
    pending = service.request_code(ALICE)
    assert pending is not None

    with auth_db.connect() as blocker, ThreadPoolExecutor(max_workers=1) as executor:
        transaction = blocker.begin()
        blocker.execute(
            text("SELECT otp_id FROM auth_otp WHERE email = :e FOR UPDATE"), {"e": ALICE}
        )
        future = executor.submit(service.verify_code, ALICE, pending.code)
        wait_for_lock_waiter(auth_db)
        blocker.execute(
            text("UPDATE auth_otp SET consumed_at = :now WHERE email = :e"),
            {"now": clock.now, "e": ALICE},
        )
        transaction.commit()

        with pytest.raises(InvalidOrExpiredCodeError):
            future.result(timeout=LOCK_WAIT_TIMEOUT_SECONDS)

    assert rows(auth_db, "SELECT session_id FROM user_session") == []


def test_code_state_constraint_forbids_consumed_and_invalidated(
    auth_db: Engine, service: AuthService, clock: FakeClock, alice: int
) -> None:
    assert service.request_code(ALICE) is not None

    with pytest.raises(IntegrityError, match="ck_auth_otp_single_terminal_state"):
        with auth_db.begin() as connection:
            connection.execute(
                text("UPDATE auth_otp SET consumed_at = :now, invalidated_at = :now"),
                {"now": clock.now},
            )
