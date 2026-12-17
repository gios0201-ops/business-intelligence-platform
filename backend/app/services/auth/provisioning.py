"""Заведение пользователей администратором (D60).

Саморегистрации нет: пользователь появляется только через явную операцию — сейчас CLI,
позже Admin API. Правило разрешённых доменов (D18.b-1) действует и здесь. Код входа при
заведении не отправляется, пароль не создаётся.
"""

from dataclasses import dataclass
from typing import Final

from sqlalchemy import Engine, text

from app.core.config import Settings
from app.services.auth.audit import write_audit
from app.services.auth.emails import InvalidEmailError, is_domain_allowed, normalize_email
from app.services.auth.errors import ProvisioningError
from app.services.auth.service import utc_now

ASSIGNABLE_ROLES: Final = ("USER", "ADMIN")
MAX_FULL_NAME_LENGTH: Final = 200


@dataclass(frozen=True, slots=True)
class ProvisioningResult:
    email: str
    user_created: bool
    role_granted: bool
    roles: tuple[str, ...]


def provision_user(
    engine: Engine,
    settings: Settings,
    *,
    email: str,
    role: str,
    full_name: str | None = None,
) -> ProvisioningResult:
    """Создаёт активного пользователя и/или выдаёт роль. Повторный вызов ничего не меняет.

    Существующий неактивный пользователь не активируется молча — это отдельное решение
    администратора, поэтому возвращается ошибка.
    """
    try:
        normalized = normalize_email(email)
    except InvalidEmailError as exc:
        raise ProvisioningError("некорректный email") from exc
    if not is_domain_allowed(normalized, settings.allowed_email_domains):
        raise ProvisioningError("домен email не входит в AUTH_ALLOWED_DOMAINS")
    if role not in ASSIGNABLE_ROLES:
        raise ProvisioningError(f"роль должна быть одной из: {', '.join(ASSIGNABLE_ROLES)}")
    name = full_name.strip() if full_name is not None else None
    if name is not None and (not name or len(name) > MAX_FULL_NAME_LENGTH):
        raise ProvisioningError(f"имя должно быть от 1 до {MAX_FULL_NAME_LENGTH} символов")

    now = utc_now()
    with engine.begin() as connection:
        role_id = connection.execute(
            text("SELECT role_id FROM role WHERE code = :code"), {"code": role}
        ).scalar_one_or_none()
        if role_id is None:
            raise ProvisioningError(f"роль {role} отсутствует в справочнике")

        # Параллельное создание того же email упрётся в UNIQUE; повторный запуск его увидит.
        user = connection.execute(
            text("SELECT user_id, is_active FROM app_user WHERE email = :email FOR UPDATE"),
            {"email": normalized},
        ).one_or_none()
        user_created = user is None
        if user is None:
            user_id = connection.execute(
                text(
                    "INSERT INTO app_user (email, full_name, is_active, created_at) "
                    "VALUES (:email, :full_name, true, :now) RETURNING user_id"
                ),
                {"email": normalized, "full_name": name, "now": now},
            ).scalar_one()
            write_audit(
                connection,
                occurred_at=now,
                action="USER_CREATED",
                entity="app_user",
                entity_id=user_id,
                user_id=None,
            )
        elif not user.is_active:
            raise ProvisioningError("пользователь существует, но неактивен")
        else:
            user_id = user.user_id

        role_granted = (
            connection.execute(
                text(
                    "INSERT INTO user_role (user_id, role_id) VALUES (:user_id, :role_id) "
                    "ON CONFLICT DO NOTHING RETURNING role_id"
                ),
                {"user_id": user_id, "role_id": role_id},
            ).scalar_one_or_none()
            is not None
        )
        if role_granted:
            write_audit(
                connection,
                occurred_at=now,
                action="ROLE_GRANTED",
                entity="app_user",
                entity_id=user_id,
                user_id=None,
                payload={"role": role},
            )

        roles = connection.execute(
            text(
                "SELECT r.code FROM user_role ur JOIN role r ON r.role_id = ur.role_id "
                "WHERE ur.user_id = :user_id ORDER BY r.code"
            ),
            {"user_id": user_id},
        ).scalars()
        return ProvisioningResult(
            email=normalized,
            user_created=user_created,
            role_granted=role_granted,
            roles=tuple(roles),
        )
