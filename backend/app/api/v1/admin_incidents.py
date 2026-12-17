"""ADMIN-only incident API; emergency owner access is a separate boundary."""

from fastapi import APIRouter, Depends, HTTPException, Response

from app.api.v1.security import require_role
from app.services.incident_core import copy_diagnostics
from app.services.incident_runtime import HEALTH, STORE, read_mail_details


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/admin",
    tags=["admin-incidents"],
    dependencies=[Depends(require_role("ADMIN")), Depends(no_store)],
)


@router.get("/system-health")
def system_health():
    return HEALTH.snapshot()


@router.get("/mail-health")
def mail_health():
    return read_mail_details()


@router.get("/incidents")
def incidents():
    rows, available = STORE.latest()
    return {"items": rows, "history_available": available}


@router.get("/incidents/{incident_id}")
def incident_details(incident_id: str):
    rows, _ = STORE.latest()
    for row in rows:
        if row["id"] == incident_id:
            return {**row, "copy_payload": copy_diagnostics(row)}
    raise HTTPException(status_code=404, detail="Incident not found")
