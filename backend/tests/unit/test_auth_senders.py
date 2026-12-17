# Modified for the Nova BI demo edition. See NOTICE.
"""Доставка кода: консольный dev-провайдер и SMTP без сети (D64)."""

import json
import logging
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage
from typing import Any

import pytest

from app.core.config import Settings
from app.services.auth import senders
from tests.observability_helpers import events, json_lines, sample

CODE = "314159"
ADDRESS = "person@example.test"
SMTP_PASSWORD = "fake-smtp-password-for-tests"
TTL = timedelta(minutes=10)


def smtp_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "auth_mail_provider": "smtp",
        "smtp_host": "smtp.example.test",
        "smtp_port": 587,
        "smtp_from": "nova-bi@example.test",
        "smtp_username": "mailer",
        "smtp_password": SMTP_PASSWORD,
    }
    values.update(overrides)
    return Settings(**values)


class FakeSmtp:
    instances: list["FakeSmtp"] = []

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.address = (host, port, timeout)
        self.calls: list[str] = []
        self.messages: list[EmailMessage] = []
        self.login_args: tuple[str, str] | None = None
        self.tls_context: ssl.SSLContext | None = None
        FakeSmtp.instances.append(self)

    def __enter__(self) -> "FakeSmtp":
        return self

    def __exit__(self, *args: object) -> None:
        self.calls.append("quit")

    def starttls(self, *, context: ssl.SSLContext | None = None) -> None:
        self.calls.append("starttls")
        self.tls_context = context

    def login(self, username: str, password: str) -> None:
        self.calls.append("login")
        self.login_args = (username, password)

    def send_message(self, message: EmailMessage) -> None:
        self.calls.append("send")
        self.messages.append(message)


@pytest.fixture
def fake_smtp(monkeypatch: pytest.MonkeyPatch) -> type[FakeSmtp]:
    FakeSmtp.instances = []
    monkeypatch.setattr(senders.smtplib, "SMTP", FakeSmtp)
    return FakeSmtp


def test_console_sender_marks_output_as_dev_only(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING, logger="app.services.auth.senders")

    senders.ConsoleOtpSender().send_code(ADDRESS, CODE, TTL)

    [record] = caplog.records
    message = record.getMessage()
    assert "DEV ONLY" in message
    assert CODE in message
    assert "p***@example.test" in message
    assert ADDRESS not in message


def test_smtp_sender_uses_starttls_login_and_sends_code(
    fake_smtp: type[FakeSmtp], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    senders.SmtpOtpSender(smtp_settings(), timeout=5.0).send_code(ADDRESS, CODE, TTL)

    [client] = fake_smtp.instances
    assert client.address == ("smtp.example.test", 587, 5.0)
    assert client.calls == ["starttls", "login", "send", "quit"]
    assert client.login_args == ("mailer", SMTP_PASSWORD)
    [message] = client.messages
    assert (message["From"], message["To"]) == ("nova-bi@example.test", ADDRESS)
    assert message["Subject"] == "Код для входа в Nova BI"
    body = message.get_content()
    assert CODE in body
    assert "10 мин" in body
    # В журнале нет ни кода, ни пароля SMTP, ни полного адреса.
    log_text = "\n".join(record.getMessage() for record in caplog.records)
    for secret in (CODE, SMTP_PASSWORD, ADDRESS):
        assert secret not in log_text


def test_smtp_starttls_verifies_server_certificate_before_login(
    fake_smtp: type[FakeSmtp], monkeypatch: pytest.MonkeyPatch
) -> None:
    """D110: STARTTLS с проверкой сертификата и имени сервера по системным CA, затем AUTH."""
    context_calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    create_default_context = ssl.create_default_context

    def recording_create_default_context(*args: Any, **kwargs: Any) -> ssl.SSLContext:
        context_calls.append((args, kwargs))
        return create_default_context(*args, **kwargs)

    monkeypatch.setattr(senders.ssl, "create_default_context", recording_create_default_context)

    senders.SmtpOtpSender(smtp_settings()).send_code(ADDRESS, CODE, TTL)

    [client] = fake_smtp.instances
    assert client.calls == ["starttls", "login", "send", "quit"]
    context = client.tls_context
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    # Штатное системное хранилище CA: без собственного cafile / capath / cadata.
    assert context_calls == [((), {})]


def test_smtp_starttls_unverified_context_when_tls_verify_disabled(
    fake_smtp: type[FakeSmtp], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Проверка отключения верификации сертификата для самоподписанных сертификатов."""
    settings = smtp_settings(smtp_tls_verify=False)
    senders.SmtpOtpSender(settings).send_code(ADDRESS, CODE, TTL)

    [client] = fake_smtp.instances
    assert client.calls == ["starttls", "login", "send", "quit"]
    context = client.tls_context
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_NONE
    assert context.check_hostname is False


def test_smtp_sender_without_starttls_and_credentials(fake_smtp: type[FakeSmtp]) -> None:
    settings = smtp_settings(smtp_starttls=False, smtp_username=None, smtp_password=None)

    senders.SmtpOtpSender(settings).send_code(ADDRESS, CODE, TTL)

    assert fake_smtp.instances[0].calls == ["send", "quit"]


@pytest.mark.parametrize("missing", ["smtp_host", "smtp_port", "smtp_from"])
def test_smtp_sender_requires_host_port_and_sender(missing: str) -> None:
    with pytest.raises(ValueError, match="SMTP_HOST, SMTP_PORT and SMTP_FROM"):
        senders.SmtpOtpSender(smtp_settings(**{missing: None}))


def test_build_sender_selects_provider() -> None:
    assert isinstance(senders.build_otp_sender(Settings()), senders.ConsoleOtpSender)
    assert isinstance(senders.build_otp_sender(smtp_settings()), senders.SmtpOtpSender)


def test_console_sender_is_refused_in_production_even_without_validation() -> None:
    # model_construct обходит валидацию настроек: вторая линия защиты — в фабрике.
    settings = Settings.model_construct(app_env="production", auth_mail_provider="console")

    with pytest.raises(ValueError, match="not allowed in production"):
        senders.build_otp_sender(settings)


def test_unexpected_sender_failure_is_logged_without_code(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class BrokenSender:
        def send_code(self, email: str, code: str, expires_in: timedelta) -> None:
            raise ConnectionError("mail server unavailable")

    caplog.set_level(logging.ERROR, logger="app.services.auth.senders")

    senders.deliver_code(BrokenSender(), ADDRESS, CODE, TTL)

    [failure] = events(caplog.records, "otp_delivery_failure")
    assert failure["recipient"] == "p***@example.test"
    assert failure["error_type"] == "ConnectionError"
    assert CODE not in json.dumps(failure)
    assert ADDRESS not in json.dumps(failure)


# --- наблюдаемость SMTP ------------------------------------------------------------------------

SERVER_REPLY = "5.7.8 authentication failed for mailer: SERVER-REPLY-MARKER"


def smtp_outcomes() -> tuple[float, float]:
    return (
        sample("nova_bi_smtp_deliveries_total", outcome="success"),
        sample("nova_bi_smtp_deliveries_total", outcome="failure"),
    )


def test_smtp_success_is_reported_as_event_and_metric(
    fake_smtp: type[FakeSmtp], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="app.services.auth.senders")
    succeeded, failed = smtp_outcomes()

    senders.deliver_code(senders.SmtpOtpSender(smtp_settings()), ADDRESS, CODE, TTL)

    [event] = events(caplog.records, "smtp_delivery_success")
    assert event["level"] == "INFO"
    assert event["recipient"] == "p***@example.test"
    assert isinstance(event["duration_ms"], float)
    assert smtp_outcomes() == (succeeded + 1, failed)


@pytest.mark.parametrize(
    ("failing_call", "error", "stage", "smtp_code"),
    [
        ("__init__", ConnectionRefusedError(111, "Connection refused"), "connect", None),
        ("starttls", ssl.SSLCertVerificationError("certificate verify failed"), "starttls", None),
        ("login", smtplib.SMTPAuthenticationError(535, SERVER_REPLY.encode()), "login", 535),
        (
            "send_message",
            smtplib.SMTPRecipientsRefused({ADDRESS: (550, b"no such user " + ADDRESS.encode())}),
            "send",
            None,
        ),
    ],
)
def test_smtp_failure_is_reported_without_secrets(
    fake_smtp: type[FakeSmtp],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failing_call: str,
    error: Exception,
    stage: str,
    smtp_code: int | None,
) -> None:
    original = getattr(FakeSmtp, failing_call)

    def fail(self: FakeSmtp, *args: Any, **kwargs: Any) -> None:
        if failing_call == "__init__":
            original(self, *args, **kwargs)
        raise error

    monkeypatch.setattr(FakeSmtp, failing_call, fail)
    caplog.set_level(logging.DEBUG)
    succeeded, failed = smtp_outcomes()

    # Ответ API не зависит от доставки: фоновая отправка не поднимает исключение.
    senders.deliver_code(senders.SmtpOtpSender(smtp_settings()), ADDRESS, CODE, TTL)

    [event] = events(caplog.records, "smtp_delivery_failure")
    assert event["level"] == "ERROR"
    assert (event["stage"], event["error_type"], event["smtp_code"]) == (
        stage,
        type(error).__name__,
        smtp_code,
    )
    assert event["recipient"] == "p***@example.test"
    assert smtp_outcomes() == (succeeded, failed + 1)
    # Одна запись о сбое: ни трассировки, ни текста исключения, ни секретов.
    log_text = "\n".join(
        json.dumps(line, ensure_ascii=False) for line in json_lines(caplog.records)
    )
    for secret in (CODE, SMTP_PASSWORD, ADDRESS, "SERVER-REPLY-MARKER", "Traceback"):
        assert secret not in log_text
    assert not events(caplog.records, "otp_delivery_failure")


def test_smtp_sender_raises_delivery_error_for_direct_callers(
    fake_smtp: type[FakeSmtp], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: FakeSmtp, username: str, password: str) -> None:
        raise smtplib.SMTPAuthenticationError(535, SERVER_REPLY.encode())

    monkeypatch.setattr(FakeSmtp, "login", refuse)

    with pytest.raises(senders.OtpDeliveryError) as raised:
        senders.SmtpOtpSender(smtp_settings()).send_code(ADDRESS, CODE, TTL)

    assert raised.value.stage == "login"
    assert SMTP_PASSWORD not in str(raised.value)
