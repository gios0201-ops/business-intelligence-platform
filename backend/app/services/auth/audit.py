"""Аудит событий входа и заведения пользователей (D60–D62).

В записи попадают только действие, сущность и пользователь. Коды, токены, их хэши и email
в payload не пишутся.
"""

import json
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, text


def write_audit(
    connection: Connection,
    *,
    occurred_at: datetime,
    action: str,
    entity: str,
    entity_id: int | None,
    user_id: int | None,
    payload: dict[str, Any] | None = None,
) -> None:
    connection.execute(
        text(
            "INSERT INTO audit_log (occurred_at, user_id, action, entity, entity_id, payload) "
            "VALUES (:occurred_at, :user_id, :action, :entity, :entity_id, CAST(:payload AS jsonb))"
        ),
        {
            "occurred_at": occurred_at,
            "user_id": user_id,
            "action": action,
            "entity": entity,
            "entity_id": None if entity_id is None else str(entity_id),
            "payload": None if payload is None else json.dumps(payload, ensure_ascii=False),
        },
    )
