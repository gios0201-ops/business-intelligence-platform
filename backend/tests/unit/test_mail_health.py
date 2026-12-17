"""Global outage regression: no identity lookup, OTP, cooldown or network per request."""

import multiprocessing
import time
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.auth import router
from app.api.v1.errors import register_error_handlers
from app.api.v1.security import get_auth_service, get_mail_circuit, get_otp_sender
from app.core.config import Settings
from app.services.auth.mail_health import MailCircuit
from app.services.auth.senders import OtpDeliveryError, SmtpOtpSender, deliver_code
from app.services.auth.service import PendingCode


def sender() -> SmtpOtpSender:
    return SmtpOtpSender(
        Settings(
            app_env="test",
            smtp_host="smtp.example.test",
            smtp_port=587,
            smtp_from="noreply@example.test",
        )
    )


def test_outage_same_response_before_identity_and_no_network(tmp_path: Path) -> None:
    circuit = MailCircuit(tmp_path / "state.json")
    circuit.failure()
    service = Mock()
    transport = sender()
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    register_error_handlers(app)
    app.dependency_overrides[get_auth_service] = lambda: service
    app.dependency_overrides[get_otp_sender] = lambda: transport
    app.dependency_overrides[get_mail_circuit] = lambda: circuit
    timings: dict[str, list[float]] = {}
    with patch("app.services.auth.senders.smtplib.SMTP") as smtp, TestClient(app) as client:
        for _ in range(20):
            for identity in [
                "active@example.test",
                "unknown@example.test",
                "inactive@example.test",
                "outsider@forbidden.test",
            ]:
                started = time.perf_counter()
                response = client.post("/api/v1/auth/request-code", json={"email": identity})
                timings.setdefault(identity, []).append(time.perf_counter() - started)
                assert response.status_code == 503
                assert response.json() == {
                    "error": {
                        "code": "MAIL_UNAVAILABLE",
                        "message": "Mail service temporarily unavailable",
                    }
                }
                assert response.headers["cache-control"] == "no-store"
        smtp.assert_not_called()
    service.request_code.assert_not_called()  # no identity query, OTP or counters
    print(
        "Outage median seconds:",
        {key: sorted(values)[len(values) // 2] for key, values in timings.items()},
    )


def test_first_failure_accepted_then_global_outage(tmp_path: Path) -> None:
    circuit = MailCircuit(tmp_path / "state.json")
    service = Mock()
    service.request_code.return_value = PendingCode(
        "active@example.test", "000000", timedelta(minutes=10)
    )
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    register_error_handlers(app)
    app.dependency_overrides[get_auth_service] = lambda: service
    app.dependency_overrides[get_otp_sender] = sender
    app.dependency_overrides[get_mail_circuit] = lambda: circuit
    with (
        patch(
            "app.services.auth.senders.smtplib.SMTP",
            side_effect=ConnectionRefusedError("private details"),
        ),
        TestClient(app) as client,
    ):
        first = client.post("/api/v1/auth/request-code", json={"email": "active@example.test"})
        assert first.status_code == 202 and first.json() == {"status": "accepted"}
        assert (
            client.post(
                "/api/v1/auth/request-code", json={"email": "unknown@example.test"}
            ).status_code
            == 503
        )
    assert service.request_code.call_count == 1


def test_recovery_and_stale_success(tmp_path: Path) -> None:
    circuit = MailCircuit(tmp_path / "state.json", clock=lambda: 100)
    circuit.failure()
    generation = circuit.generation()
    circuit.recover(Mock(side_effect=ConnectionError("private")), generation)
    assert not circuit.available(Mock())
    circuit.recover(Mock(), generation)
    assert circuit.available(Mock())
    circuit.failure()
    circuit.success(generation)
    assert not circuit.available(Mock())
    deliver_code(Mock(), "test@example.test", "000000", timedelta(minutes=10), circuit)
    assert circuit.available(Mock())


def test_probe_scheduled_once_after_ttl_without_waiting(tmp_path: Path) -> None:
    now = [100.0]
    circuit = MailCircuit(tmp_path / "state.json", clock=lambda: now[0])
    circuit.failure()
    with patch("app.services.auth.mail_health.threading.Thread") as thread:
        assert not circuit.available(Mock())
        thread.assert_not_called()
        now[0] += 61
        for _ in range(10):
            assert not circuit.available(Mock())
        assert thread.call_count == 1


def open_in_process(path: Path) -> None:
    MailCircuit(path).failure()


def test_shared_between_worker_processes(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    process = multiprocessing.Process(target=open_in_process, args=(path,))
    process.start()
    process.join(5)
    assert process.exitcode == 0
    assert not MailCircuit(path).available(Mock())


def test_probe_never_sends_mail_and_failures_sanitized() -> None:
    with patch("app.services.auth.senders.smtplib.SMTP") as smtp:
        client = smtp.return_value.__enter__.return_value
        client.noop.return_value = (250, b"OK")
        sender().probe()
        client.send_message.assert_not_called()
        client.noop.assert_called_once()
        client.noop.return_value = (421, b"private details")
        try:
            sender().probe()
        except OtpDeliveryError as exc:
            assert "private" not in str(exc)
        else:
            raise AssertionError("Failed probe accepted")
