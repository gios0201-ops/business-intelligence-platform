# Modified for the Nova BI demo edition. See NOTICE.
"""Доставка одноразового кода (D64).

Сервис входа знает только протокол `OtpSender`; SMTP и консоль — взаимозаменяемые
реализации. Параметры SMTP не подтверждены (D18.b-2) и задаются только окружением.
"""

import logging
import smtplib
import ssl
import time
from datetime import timedelta
from email.message import EmailMessage
from typing import Protocol

from app.core import metrics
from app.core.config import Settings
from app.core.request_context import get_request_id
from app.services.auth.emails import mask_email
from app.services.auth.mail_health import MailCircuit
from app.services.incident_runtime import STORE

logger = logging.getLogger(__name__)


class OtpDeliveryError(RuntimeError):
    """Доставка не удалась; событие со стадией и типом ошибки уже записано отправителем."""

    def __init__(self, stage: str) -> None:
        super().__init__(f"OTP delivery failed at stage {stage}")
        self.stage = stage


class OtpSender(Protocol):
    def send_code(self, email: str, code: str, expires_in: timedelta) -> None: ...


class ConsoleOtpSender:
    """DEV ONLY: печатает код в журнал backend. В production запрещён настройками."""

    def send_code(self, email: str, code: str, expires_in: timedelta) -> None:
        minutes = int(expires_in.total_seconds() // 60)
        logger.warning(
            "DEV ONLY OTP (console mail provider) for %s: %s (valid %d min)",
            mask_email(email),
            code,
            minutes,
        )


def _message_text(code: str, expires_in: timedelta) -> str:
    minutes = int(expires_in.total_seconds() // 60)
    return (
        f"Код для входа в Nova BI: {code}\n\n"
        f"Код действует {minutes} мин. Если вы не запрашивали вход, проигнорируйте письмо.\n"
    )


class SmtpOtpSender:
    """Отправка кода через SMTP. Код и пароль SMTP в журнал не пишутся.

    Транспорт (D110): обычное соединение → STARTTLS с проверкой сертификата и имени сервера по
    системному хранилищу CA → AUTH → отправка. Неявный TLS (SMTPS, порт 465) не поддерживается;
    настройки отклоняют такой порт и учётные данные без STARTTLS.
    """

    def __init__(self, settings: Settings, *, timeout: float = 10.0) -> None:
        if settings.smtp_host is None or settings.smtp_port is None or settings.smtp_from is None:
            raise ValueError("SMTP_HOST, SMTP_PORT and SMTP_FROM are required for smtp provider")
        self._host = settings.smtp_host
        self._port = settings.smtp_port
        self._sender = settings.smtp_from
        self._username = settings.smtp_username
        self._password = settings.smtp_password
        self._starttls = settings.smtp_starttls
        self._tls_verify = settings.smtp_tls_verify
        self._timeout = timeout

    def send_code(self, email: str, code: str, expires_in: timedelta) -> None:
        started = time.perf_counter()
        stage = "compose"
        try:
            message = EmailMessage()
            message["From"] = self._sender
            message["To"] = email
            message["Subject"] = "Код для входа в Nova BI"
            message.set_content(_message_text(code, expires_in))

            stage = "connect"
            with smtplib.SMTP(self._host, self._port, timeout=self._timeout) as client:
                if self._starttls:
                    stage = "starttls"
                    # Без явного контекста smtplib не проверяет сертификат (CERT_NONE).
                    # При smtp_tls_verify=True проверяется доверенная цепочка CA и имя хоста;
                    # при smtp_tls_verify=False проверка отключается для корпоративных
                    # или self-signed сертификатов.
                    if self._tls_verify:
                        tls_context = ssl.create_default_context()
                    else:
                        tls_context = ssl._create_unverified_context()
                    client.starttls(context=tls_context)
                if self._username is not None and self._password is not None:
                    stage = "login"
                    client.login(self._username, self._password.get_secret_value())
                stage = "send"
                client.send_message(message)
        except Exception as exc:
            metrics.SMTP_DELIVERIES.labels(outcome=metrics.FAILURE).inc()
            _log_delivery(
                logging.ERROR,
                "smtp_delivery_failure",
                email,
                started,
                stage=stage,
                error_type=type(exc).__name__,
                smtp_code=getattr(exc, "smtp_code", None),
            )
            raise OtpDeliveryError(stage) from exc
        metrics.SMTP_DELIVERIES.labels(outcome=metrics.SUCCESS).inc()
        _log_delivery(logging.INFO, "smtp_delivery_success", email, started)

    def probe(self) -> None:
        """Check connection/TLS/auth without a recipient, message or auth record."""
        stage = "connect"
        try:
            with smtplib.SMTP(self._host, self._port, timeout=self._timeout) as client:
                if self._starttls:
                    stage = "starttls"
                    context = (
                        ssl.create_default_context()
                        if self._tls_verify
                        else ssl._create_unverified_context()
                    )
                    client.starttls(context=context)
                if self._username is not None and self._password is not None:
                    stage = "login"
                    client.login(self._username, self._password.get_secret_value())
                stage = "noop"
                code, _ = client.noop()
                if code != 250:
                    raise OtpDeliveryError(stage)
        except Exception as exc:
            logger.warning(
                "SMTP_RECOVERY_FAILURE",
                extra={"event_fields": {"stage": stage, "error_type": type(exc).__name__}},
            )
            raise OtpDeliveryError(stage) from exc


def _log_delivery(level: int, event: str, email: str, started: float, **fields: object) -> None:
    """Событие доставки для оператора: адрес маскирован, кода и пароля в записи нет.

    Текст и трассировка исключения SMTP не пишутся: в них бывают полный адрес получателя
    (`SMTPRecipientsRefused`) и ответ сервера. Для разбора достаточно стадии (`connect`,
    `starttls`, `login`, `send`), типа ошибки и кода ответа SMTP.
    """
    logger.log(
        level,
        event,
        extra={
            "event_fields": {
                "recipient": mask_email(email),
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                **fields,
            }
        },
    )


def build_otp_sender(settings: Settings) -> OtpSender:
    if settings.auth_mail_provider == "smtp":
        return SmtpOtpSender(settings)
    if settings.app_env == "production":
        # Настройки уже запрещают console в production; это страховка от обхода валидации.
        raise ValueError("console mail provider is not allowed in production")
    return ConsoleOtpSender()


def deliver_code(
    sender: OtpSender,
    email: str,
    code: str,
    expires_in: timedelta,
    circuit: MailCircuit | None = None,
) -> None:
    """Фоновая доставка: ошибка отправки не раскрывается клиенту и не валит запрос."""
    generation = circuit.generation() if circuit is not None else 0
    try:
        sender.send_code(email, code, expires_in)
    except OtpDeliveryError as exc:
        # Recipient rejection is not an infrastructure-wide outage.
        if circuit is not None and not isinstance(exc.__cause__, smtplib.SMTPRecipientsRefused):
            circuit.failure()
            STORE.record(
                "Mail", "MAIL", exc.__cause__, request_id=get_request_id(), stage=exc.stage
            )
        # Отправитель уже записал `smtp_delivery_failure` и метрику; повтор не нужен.
        return
    except Exception as exc:
        if circuit is not None:
            circuit.failure()
            STORE.record("Mail", "MAIL", exc, request_id=get_request_id())
        logger.error(
            "otp_delivery_failure",
            exc_info=exc,
            extra={"event_fields": {"recipient": mask_email(email)}},
        )
    else:
        if circuit is not None:
            circuit.success(generation)
