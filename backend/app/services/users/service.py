"""Список, заведение и изменение пользователей (D73–D76).

Инварианты:

* штатный вывод из системы — `is_active = false`; полное удаление учётной записи (D148) —
  отдельная операция, которая убирает только учётную запись, а историю сохраняет;
* email неизменяем;
* администратор не может через API отключить себя или снять с себя роль ADMIN;
* в системе всегда остаётся хотя бы один активный пользователь с ролью ADMIN. Все изменения,
  способные уменьшить число активных администраторов, сериализуются блокировкой строки роли
  ADMIN (`FOR NO KEY UPDATE`) и проверяют инвариант после изменения в той же транзакции;
* отключение пользователя в той же транзакции отзывает все его сессии — после повторного
  включения старая cookie не оживает;
* изменение и запись аудита с реальным исполнителем фиксируются атомарно.

Права исполнителя (активный ADMIN) проверяются при аутентификации запроса, как во всём API.
Если исполнителя отключили параллельно, его уже начатый запрос не может оставить систему без
администратора: это гарантирует инвариант, а не повторная проверка прав.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from sqlalchemy import Connection, Engine, text

from app.core.config import Settings
from app.services.auth.audit import write_audit
from app.services.auth.emails import is_domain_allowed
from app.services.auth.service import AuthPrincipal, Clock, utc_now
from app.services.calculations.context import snapshot_connection
from app.services.users.errors import (
    CannotDeleteSelfError,
    CannotModifySelfAccessError,
    DeleteConfirmationMismatchError,
    EmailDomainNotAllowedError,
    LastActiveAdminRequiredError,
    UserAlreadyExistsError,
    UserNotFoundError,
)

ADMIN_ROLE: Final = "ADMIN"
ASSIGNABLE_ROLES: Final = ("USER", "ADMIN")
MAX_PAGE_SIZE: Final = 100

_USER_COLUMNS = (
    "u.user_id, u.email, u.full_name, u.is_active, u.created_at, u.last_login_at, "
    "coalesce(array_agg(r.code ORDER BY r.code) FILTER (WHERE r.code IS NOT NULL), '{}') AS roles"
)
_USER_JOINS = (
    "FROM app_user u "
    "LEFT JOIN user_role ur ON ur.user_id = u.user_id "
    "LEFT JOIN role r ON r.role_id = ur.role_id"
)


#: Куда записывается снимок автора при удалении учётной записи (D148): таблица, колонка
#: со ссылкой на пользователя и колонка снимка. Ссылка обнуляется, снимок остаётся.
IDENTITY_SNAPSHOTS: Final[tuple[tuple[str, str, str], ...]] = (
    ("import_batch", "uploaded_by", "uploaded_by_email"),
    ("import_batch", "applied_by", "applied_by_email"),
    ("period_data_status", "changed_by", "changed_by_email"),
    ("plan_version", "activated_by", "activated_by_email"),
    ("audit_log", "user_id", "user_email"),
)

#: Ссылки без снимка: приложение автора из них не показывает, сами строки остаются.
IDENTITY_REFERENCES: Final[tuple[tuple[str, str], ...]] = (
    ("app_setting", "updated_by"),
    ("app_user", "created_by"),
    ("dataset_version_active", "activated_by"),
    ("dataset_version_log", "changed_by"),
    ("map_limit_article_category", "confirmed_by"),
    ("map_source_article", "confirmed_by"),
    ("period_actualization", "updated_by"),
    ("period_status_log", "changed_by"),
    ("plan_version", "created_by"),
)


@dataclass(frozen=True, slots=True)
class DeletedUser:
    """Личность удалённой учётной записи: то, что остаётся в аудите и в истории."""

    user_id: int
    email: str
    full_name: str | None
    revoked_sessions: int
    removed_roles: int


@dataclass(frozen=True, slots=True)
class ManagedUser:
    user_id: int
    email: str
    full_name: str | None
    is_active: bool
    roles: tuple[str, ...]
    created_at: datetime
    last_login_at: datetime | None


@dataclass(frozen=True, slots=True)
class UserPage:
    items: tuple[ManagedUser, ...]
    total: int


class _Unset:
    def __repr__(self) -> str:
        return "UNSET"


UNSET: Final = _Unset()


@dataclass(frozen=True, slots=True)
class UserChanges:
    """Частичное изменение: `UNSET` — поле не передано; `None` у имени — очистить имя."""

    full_name: str | None | _Unset = UNSET
    is_active: bool | _Unset = UNSET
    roles: frozenset[str] | _Unset = UNSET


def _to_user(row: Any) -> ManagedUser:
    return ManagedUser(
        user_id=row.user_id,
        email=row.email,
        full_name=row.full_name,
        is_active=row.is_active,
        roles=tuple(row.roles),
        created_at=row.created_at,
        last_login_at=row.last_login_at,
    )


def _like_pattern(query: str) -> str:
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class UserManagementService:
    def __init__(self, engine: Engine, settings: Settings, *, clock: Clock = utc_now) -> None:
        self._engine = engine
        self._allowed_domains = settings.allowed_email_domains
        self._clock = clock

    # --- список --------------------------------------------------------------------------

    def list_users(
        self,
        *,
        limit: int,
        offset: int,
        query: str | None = None,
        active: bool | None = None,
    ) -> UserPage:
        """Страница пользователей: число и страница — два запроса в одном снимке, без N+1."""
        conditions: list[str] = []
        params: dict[str, Any] = {"limit": min(limit, MAX_PAGE_SIZE), "offset": offset}
        search = (query or "").strip().lower()
        if search:
            conditions.append(
                "(u.email LIKE :pattern ESCAPE '\\' "
                "OR lower(coalesce(u.full_name, '')) LIKE :pattern ESCAPE '\\')"
            )
            params["pattern"] = _like_pattern(search)
        if active is not None:
            conditions.append("u.is_active = :active")
            params["active"] = active
        where = f"WHERE {' AND '.join(conditions)} " if conditions else ""

        with snapshot_connection(self._engine) as connection:
            total = connection.execute(
                text(f"SELECT count(*) FROM app_user u {where}"), params
            ).scalar_one()
            rows = connection.execute(
                text(
                    f"SELECT {_USER_COLUMNS} {_USER_JOINS} {where}"
                    "GROUP BY u.user_id ORDER BY u.email, u.user_id LIMIT :limit OFFSET :offset"
                ),
                params,
            ).all()
        return UserPage(items=tuple(_to_user(row) for row in rows), total=int(total))

    # --- заведение ---------------------------------------------------------------------------

    def create_user(
        self,
        actor: AuthPrincipal,
        *,
        email: str,
        full_name: str | None,
        roles: Collection[str],
    ) -> ManagedUser:
        """Новый активный пользователь. `email` уже нормализован. Код входа не отправляется."""
        if not is_domain_allowed(email, self._allowed_domains):
            raise EmailDomainNotAllowedError
        desired = sorted(self._checked_roles(roles))
        now = self._clock()
        with self._engine.begin() as connection:
            role_ids = self._role_ids(connection, desired)
            created = connection.execute(
                text(
                    "INSERT INTO app_user (email, full_name, is_active, created_at, created_by) "
                    "VALUES (:email, :full_name, true, :now, :actor) "
                    "ON CONFLICT (email) DO NOTHING RETURNING user_id"
                ),
                {"email": email, "full_name": full_name, "now": now, "actor": actor.user_id},
            ).scalar_one_or_none()
            if created is None:
                raise UserAlreadyExistsError
            self._audit(connection, actor, now, "USER_CREATED", created)
            for code in desired:
                connection.execute(
                    text("INSERT INTO user_role (user_id, role_id) VALUES (:user_id, :role_id)"),
                    {"user_id": created, "role_id": role_ids[code]},
                )
                self._audit(connection, actor, now, "ROLE_GRANTED", created, {"role": code})
            return self._load(connection, created)

    # --- изменение -----------------------------------------------------------------------------

    def update_user(self, actor: AuthPrincipal, user_id: int, changes: UserChanges) -> ManagedUser:
        if not isinstance(changes.roles, _Unset):
            self._checked_roles(changes.roles)
        now = self._clock()
        touches_access = not isinstance(changes.is_active, _Unset) or not isinstance(
            changes.roles, _Unset
        )
        with self._engine.begin() as connection:
            if touches_access:
                # Точка сериализации для всех изменений, способных уменьшить число активных
                # администраторов. NO KEY UPDATE не блокирует вставки user_role по внешнему ключу.
                connection.execute(
                    text("SELECT role_id FROM role WHERE code = :code FOR NO KEY UPDATE"),
                    {"code": ADMIN_ROLE},
                ).scalar_one()
            target = connection.execute(
                text(
                    "SELECT user_id, full_name, is_active FROM app_user "
                    "WHERE user_id = :user_id FOR UPDATE"
                ),
                {"user_id": user_id},
            ).one_or_none()
            if target is None:
                raise UserNotFoundError
            current_roles = frozenset(
                connection.execute(
                    text(
                        "SELECT r.code FROM user_role ur JOIN role r ON r.role_id = ur.role_id "
                        "WHERE ur.user_id = :user_id"
                    ),
                    {"user_id": user_id},
                ).scalars()
            )
            deactivating = changes.is_active is False and target.is_active
            revoking_admin = (
                not isinstance(changes.roles, _Unset)
                and ADMIN_ROLE in current_roles
                and ADMIN_ROLE not in changes.roles
            )
            if actor.user_id == user_id and (deactivating or revoking_admin):
                raise CannotModifySelfAccessError

            if not isinstance(changes.full_name, _Unset) and changes.full_name != target.full_name:
                connection.execute(
                    text("UPDATE app_user SET full_name = :full_name WHERE user_id = :user_id"),
                    {"full_name": changes.full_name, "user_id": user_id},
                )
                self._audit(connection, actor, now, "USER_NAME_UPDATED", user_id)

            if not isinstance(changes.is_active, _Unset) and changes.is_active != target.is_active:
                connection.execute(
                    text("UPDATE app_user SET is_active = :active WHERE user_id = :user_id"),
                    {"active": changes.is_active, "user_id": user_id},
                )
                if changes.is_active:
                    self._audit(connection, actor, now, "USER_ACTIVATED", user_id)
                else:
                    revoked = connection.execute(
                        text(
                            "UPDATE user_session SET revoked_at = :now "
                            "WHERE user_id = :user_id AND revoked_at IS NULL"
                        ),
                        {"now": now, "user_id": user_id},
                    ).rowcount
                    self._audit(
                        connection,
                        actor,
                        now,
                        "USER_DEACTIVATED",
                        user_id,
                        {"revoked_sessions": revoked},
                    )

            if not isinstance(changes.roles, _Unset):
                self._apply_roles(connection, actor, now, user_id, current_roles, changes.roles)

            if (deactivating and ADMIN_ROLE in current_roles) or (
                revoking_admin and target.is_active
            ):
                self._require_active_admin(connection)
            return self._load(connection, user_id)

    def delete_user(self, actor: AuthPrincipal, user_id: int, *, confirmation: str) -> DeletedUser:
        """Полностью удаляет учётную запись, сохраняя историю и аудит (D148).

        Что исчезает: строка `app_user`, роли, сессии и коды входа — войти под этой записью
        больше нельзя, и в списке пользователей её нет. Что остаётся: все исторические строки.
        Ссылки на пользователя обнуляются, но там, где приложение показывает автора, перед
        этим сохраняется его email — иначе загрузка выглядела бы пришедшей из CLI.

        `confirmation` — email удаляемого пользователя: подтверждение вводит человек, и оно
        проверяется на сервере, а не только в интерфейсе.

        Raises:
            UserNotFoundError: учётной записи нет (в том числе при повторном удалении).
            CannotDeleteSelfError: администратор удаляет себя.
            DeleteConfirmationMismatchError: подтверждение не совпало с email.
            LastActiveAdminRequiredError: удаление оставило бы систему без администратора.
        """
        if actor.user_id == user_id:
            raise CannotDeleteSelfError
        now = self._clock()
        with self._engine.begin() as connection:
            # Та же точка сериализации, что у отключения и снятия роли: число активных
            # администраторов не может уменьшиться двумя запросами одновременно.
            connection.execute(
                text("SELECT role_id FROM role WHERE code = :code FOR NO KEY UPDATE"),
                {"code": ADMIN_ROLE},
            ).scalar_one()
            target = connection.execute(
                text(
                    "SELECT user_id, email, full_name FROM app_user "
                    "WHERE user_id = :user_id FOR UPDATE"
                ),
                {"user_id": user_id},
            ).one_or_none()
            if target is None:
                raise UserNotFoundError
            if confirmation.strip().casefold() != target.email.casefold():
                raise DeleteConfirmationMismatchError

            # Аудит пишется до удаления: его автор — исполнитель, а личность удалённого
            # хранится в payload и переживает удаление (D148).
            self._audit(
                connection,
                actor,
                now,
                "USER_DELETED",
                user_id,
                {"email": target.email, "full_name": target.full_name},
            )
            for table, reference, snapshot in IDENTITY_SNAPSHOTS:
                connection.execute(
                    text(
                        f"UPDATE {table} SET {snapshot} = :email, {reference} = NULL "
                        f"WHERE {reference} = :user_id"
                    ),
                    {"email": target.email, "user_id": user_id},
                )
            for table, reference in IDENTITY_REFERENCES:
                connection.execute(
                    text(f"UPDATE {table} SET {reference} = NULL WHERE {reference} = :user_id"),
                    {"user_id": user_id},
                )
            revoked = connection.execute(
                text("DELETE FROM user_session WHERE user_id = :user_id"), {"user_id": user_id}
            ).rowcount
            removed_roles = connection.execute(
                text("DELETE FROM user_role WHERE user_id = :user_id"), {"user_id": user_id}
            ).rowcount
            # Коды входа привязаны к адресу, а не к строке пользователя.
            connection.execute(
                text("DELETE FROM auth_otp WHERE lower(email) = lower(:email)"),
                {"email": target.email},
            )
            connection.execute(
                text("DELETE FROM app_user WHERE user_id = :user_id"), {"user_id": user_id}
            )
            self._require_active_admin(connection)
            return DeletedUser(
                user_id=user_id,
                email=target.email,
                full_name=target.full_name,
                revoked_sessions=revoked,
                removed_roles=removed_roles,
            )

    # --- внутреннее ---------------------------------------------------------------------------

    def _apply_roles(
        self,
        connection: Connection,
        actor: AuthPrincipal,
        now: datetime,
        user_id: int,
        current: frozenset[str],
        desired: frozenset[str],
    ) -> None:
        granted = sorted(desired - current)
        revoked = sorted(current - desired)
        role_ids = self._role_ids(connection, [*granted, *revoked])
        for code in granted:
            connection.execute(
                text("INSERT INTO user_role (user_id, role_id) VALUES (:user_id, :role_id)"),
                {"user_id": user_id, "role_id": role_ids[code]},
            )
            self._audit(connection, actor, now, "ROLE_GRANTED", user_id, {"role": code})
        for code in revoked:
            connection.execute(
                text("DELETE FROM user_role WHERE user_id = :user_id AND role_id = :role_id"),
                {"user_id": user_id, "role_id": role_ids[code]},
            )
            self._audit(connection, actor, now, "ROLE_REVOKED", user_id, {"role": code})

    @staticmethod
    def _checked_roles(roles: Collection[str]) -> frozenset[str]:
        unknown = set(roles) - set(ASSIGNABLE_ROLES)
        if unknown:
            raise ValueError(f"unknown roles: {sorted(unknown)}")
        return frozenset(roles)

    @staticmethod
    def _role_ids(connection: Connection, codes: Sequence[str]) -> dict[str, int]:
        if not codes:
            return {}
        rows = connection.execute(
            text("SELECT code, role_id FROM role WHERE code = ANY(:codes)"), {"codes": list(codes)}
        ).all()
        found = {row.code: row.role_id for row in rows}
        missing = set(codes) - found.keys()
        if missing:
            # Роли USER / ADMIN заведены миграцией 0007; их отсутствие — повреждённый справочник.
            raise RuntimeError(f"roles are missing from the role table: {sorted(missing)}")
        return found

    @staticmethod
    def _require_active_admin(connection: Connection) -> None:
        remaining = connection.execute(
            text(
                "SELECT count(*) FROM app_user u "
                "JOIN user_role ur ON ur.user_id = u.user_id "
                "JOIN role r ON r.role_id = ur.role_id "
                "WHERE r.code = :code AND u.is_active"
            ),
            {"code": ADMIN_ROLE},
        ).scalar_one()
        if remaining < 1:
            raise LastActiveAdminRequiredError

    @staticmethod
    def _load(connection: Connection, user_id: int) -> ManagedUser:
        row = connection.execute(
            text(
                f"SELECT {_USER_COLUMNS} {_USER_JOINS} "
                "WHERE u.user_id = :user_id GROUP BY u.user_id"
            ),
            {"user_id": user_id},
        ).one()
        return _to_user(row)

    @staticmethod
    def _audit(
        connection: Connection,
        actor: AuthPrincipal,
        now: datetime,
        action: str,
        user_id: int,
        payload: dict[str, Any] | None = None,
    ) -> None:
        write_audit(
            connection,
            occurred_at=now,
            action=action,
            entity="app_user",
            entity_id=user_id,
            user_id=actor.user_id,
            payload=payload,
        )
