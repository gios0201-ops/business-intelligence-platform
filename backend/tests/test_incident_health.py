"""Backend health aggregation and recovery sources, not UI-only mocks."""

from app.services import incident_runtime as runtime


def test_mail_health_uses_existing_circuit_without_probe(tmp_path, monkeypatch):
    from app.services.auth.mail_health import MailCircuit

    now = [100.0]
    circuit = MailCircuit(tmp_path / "mail.json", clock=lambda: now[0])
    recovered = []
    monkeypatch.setattr(runtime.STORE, "recover", recovered.append)
    circuit.failure()
    assert circuit.snapshot()["state"] == "UNAVAILABLE"
    assert circuit.snapshot()["failure_count"] == 1
    now[0] = 161.0

    def failing_probe():
        raise ConnectionRefusedError("SMTP internals not exposed")

    circuit.recover(failing_probe, circuit.generation())
    assert circuit.snapshot()["probe_result"] == "FAILED"
    assert circuit.snapshot()["last_probe"] == 161.0
    circuit.recover(lambda: None, circuit.generation())
    snapshot = circuit.snapshot()
    assert snapshot["state"] == "AVAILABLE"
    assert snapshot["last_success"] == 161.0
    assert snapshot["probe_result"] == "SUCCESS"
    assert recovered == ["Mail"]


def test_dependency_failures_are_safe_and_do_not_require_identity(monkeypatch):
    def fail():
        raise ConnectionRefusedError("internal-host:5432 password=never-display")

    monkeypatch.setattr(runtime, "diagnostics_engine", fail)
    result = runtime.read_health()
    assert result["Database"] == "UNAVAILABLE"
    assert result["API"] == "AVAILABLE"
    assert "never-display" not in str(result)
