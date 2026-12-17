# Modified for the Nova BI demo edition. See NOTICE.
"""Email-independent circuit shared by uvicorn workers in one Linux container.

No identity, SMTP credentials or OTPs are stored. The filesystem must be shared
by all workers; separate containers require a shared store before scaling out.
"""

import fcntl
import json
import logging
import math
import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class MailCircuit:
    def __init__(self, path: Path, *, ttl: float = 60, clock: Callable[[], float] = time.time):
        self.path = path
        self.ttl = ttl
        self.clock = clock

    @contextmanager
    def _state(self) -> Iterator[dict[str, Any]]:
        # Never unlink the lock inode: all worker processes must lock the same file.
        with self.path.with_suffix(".lock").open("a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = {"unavailable": False, "generation": 0, "retry_at": 0, "lease_until": 0}
            if self.path.exists():
                try:
                    state = json.loads(self.path.read_text())
                except json.JSONDecodeError:
                    # Fail closed and recover via the same identity-independent probe.
                    state["unavailable"] = True
            yield state
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(state))
            os.replace(temporary, self.path)  # crash cannot leave a partial shared state

    def failure(self) -> None:
        with self._state() as state:
            opened = not state["unavailable"]
            state.update(
                unavailable=True,
                generation=state["generation"] + 1,
                retry_at=self.clock() + self.ttl,
                lease_until=0,
                last_failure=self.clock(),
            )
        if opened:
            logger.warning("MAIL_CIRCUIT_OPEN")

    def generation(self) -> int:
        with self._state() as state:
            return int(state["generation"])

    def success(self, generation: int) -> None:
        with self._state() as state:
            if state["generation"] != generation:
                return  # An older successful operation cannot undo a newer outage.
            closed = state["unavailable"]
            state.update(
                unavailable=False,
                retry_at=0,
                lease_until=0,
                last_success=self.clock(),
            )
        if closed:
            logger.info("MAIL_CIRCUIT_CLOSED")
            from app.services.incident_runtime import STORE

            STORE.recover("Mail")

    def available(self, probe: Callable[[], None]) -> bool:
        launch = False
        with self._state() as state:
            if not state["unavailable"]:
                return True
            now = self.clock()
            if now >= max(state["retry_at"], state["lease_until"]):
                state["lease_until"] = now + 60  # bounded transport timeout; worker-crash recovery
                generation = int(state["generation"])
                launch = True
        if launch:
            threading.Thread(target=self.recover, args=(probe, generation), daemon=True).start()
        return False  # Never wait for SMTP, and never choose a probe by identity.

    def recover(self, probe: Callable[[], None], generation: int) -> None:
        with self._state() as state:
            if state["generation"] == generation:
                state["last_probe"] = self.clock()
                state["probe_result"] = "RUNNING"
        try:
            probe()
        except Exception:
            # SMTP probe logs stage/type only; do not log exception text or secrets here.
            with self._state() as state:
                if state["generation"] == generation:
                    state.update(
                        retry_at=self.clock() + self.ttl,
                        lease_until=0,
                        probe_result="FAILED",
                    )
            logger.warning("SMTP_RECOVERY_FAILED")
        else:
            self.success(generation)
            with self._state() as state:
                if state["generation"] == generation:
                    state["probe_result"] = "SUCCESS"
            logger.info("SMTP_RECOVERY")

    def snapshot(self) -> dict[str, Any]:
        """Diagnostic view of the same shared circuit; no network/identity probe."""
        with self._state() as state:

            def number(key: str) -> float | int | None:
                value = state.get(key)
                return (
                    value
                    if isinstance(value, int | float)
                    and not isinstance(value, bool)
                    and 0 <= value <= 10**12
                    and math.isfinite(value)
                    else None
                )

            probe_result = state.get("probe_result")
            return {
                "state": "UNAVAILABLE" if state["unavailable"] else "AVAILABLE",
                "failure_count": number("generation"),
                "last_failure": number("last_failure"),
                "last_success": number("last_success"),
                "last_probe": number("last_probe"),
                "probe_result": probe_result
                if isinstance(probe_result, str)
                and probe_result in {"RUNNING", "SUCCESS", "FAILED"}
                else "UNKNOWN",
            }


MAIL_CIRCUIT = MailCircuit(Path("/tmp/nova-bi-mail-circuit.json"))
