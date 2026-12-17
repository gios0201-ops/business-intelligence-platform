"""`/api/v1/admin/users` — управление пользователями и ролями (D73–D76).

Только ADMIN. Маршрут проверяет запрос, вызывает сервис и отображает результат; правила
(домены, самозащита, последний администратор, отзыв сессий, аудит) — в
`app.services.users.service`. Штатный вывод из системы — `is_active = false`; `DELETE`
полностью удаляет учётную запись и требует подтверждения email (D148).
"""

from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy import Engine

from app.api.v1.errors import NO_STORE
from app.api.v1.schemas.admin_users import (
    AdminUser,
    AdminUserList,
    CreateUserRequest,
    DeletedUserResponse,
    DeleteUserRequest,
    UpdateUserRequest,
)
from app.api.v1.schemas.errors import ErrorResponse
from app.api.v1.security import SettingsDep, require_role
from app.core.database import get_engine
from app.services.auth.service import AuthPrincipal
from app.services.users.service import (
    MAX_PAGE_SIZE,
    UNSET,
    ManagedUser,
    UserChanges,
    UserManagementService,
)

DEFAULT_PAGE_SIZE: Final = 50
MAX_QUERY_LENGTH: Final = 200

require_admin = require_role("ADMIN")
AdminPrincipal = Annotated[AuthPrincipal, Depends(require_admin)]

router = APIRouter(prefix="/admin/users", tags=["admin"])

ACCESS_RESPONSES: Final[dict[int | str, dict[str, object]]] = {
    401: {"model": ErrorResponse, "description": "Нет действующей сессии"},
    403: {"model": ErrorResponse, "description": "Нет роли ADMIN или не пройдена проверка CSRF"},
}


def get_user_service(
    engine: Annotated[Engine, Depends(get_engine)], settings: SettingsDep
) -> UserManagementService:
    return UserManagementService(engine, settings)


UserServiceDep = Annotated[UserManagementService, Depends(get_user_service)]


def _admin_user(user: ManagedUser) -> AdminUser:
    return AdminUser(
        id=user.user_id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        roles=list(user.roles),
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


@router.get(
    "",
    response_model=AdminUserList,
    summary="Список пользователей",
    responses=ACCESS_RESPONSES,
)
def list_users(
    response: Response,
    _: AdminPrincipal,
    service: UserServiceDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
    q: Annotated[
        str | None, Query(max_length=MAX_QUERY_LENGTH, description="Поиск по email и имени")
    ] = None,
    active: Annotated[bool | None, Query(description="Только активные / отключённые")] = None,
) -> AdminUserList:
    page = service.list_users(limit=limit, offset=offset, query=q, active=active)
    response.headers.update(NO_STORE)
    return AdminUserList(
        items=[_admin_user(user) for user in page.items],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=AdminUser,
    summary="Завести пользователя",
    description="Пользователь создаётся активным; код входа не отправляется, пароля нет.",
    responses={
        **ACCESS_RESPONSES,
        400: {"model": ErrorResponse, "description": "Домен email не разрешён"},
        409: {"model": ErrorResponse, "description": "Пользователь с таким email уже есть"},
    },
)
def create_user(
    body: CreateUserRequest,
    response: Response,
    actor: AdminPrincipal,
    service: UserServiceDep,
) -> AdminUser:
    user = service.create_user(actor, email=body.email, full_name=body.full_name, roles=body.roles)
    response.headers.update(NO_STORE)
    return _admin_user(user)


@router.patch(
    "/{user_id}",
    response_model=AdminUser,
    summary="Изменить пользователя",
    description=(
        "Меняются только переданные поля: `full_name`, `is_active`, `roles`. Email неизменяем. "
        "Отключение отзывает все сессии пользователя."
    ),
    responses={
        **ACCESS_RESPONSES,
        404: {"model": ErrorResponse, "description": "Пользователь не найден"},
        409: {
            "model": ErrorResponse,
            "description": "Изменение собственного доступа или последнего администратора",
        },
    },
)
def update_user(
    user_id: Annotated[int, Path(ge=1)],
    body: UpdateUserRequest,
    response: Response,
    actor: AdminPrincipal,
    service: UserServiceDep,
) -> AdminUser:
    fields = body.model_fields_set
    changes = UserChanges(
        full_name=body.full_name if "full_name" in fields else UNSET,
        is_active=body.is_active if "is_active" in fields and body.is_active is not None else UNSET,
        roles=frozenset(body.roles) if "roles" in fields and body.roles is not None else UNSET,
    )
    user = service.update_user(actor, user_id, changes)
    response.headers.update(NO_STORE)
    return _admin_user(user)


@router.delete(
    "/{user_id}",
    response_model=DeletedUserResponse,
    summary="Полностью удалить пользователя",
    description=(
        "Удаляет учётную запись целиком: роли, сессии и коды входа. Вход под ней становится "
        "невозможен, и в списке её больше нет. История загрузок, периодов, версий плана и "
        "аудит сохраняются: ссылки на пользователя обнуляются, а его email остаётся снимком "
        "там, где приложение показывает автора. Подтверждение — email удаляемого "
        "пользователя. Себя и последнего активного администратора удалить нельзя."
    ),
    responses={
        **ACCESS_RESPONSES,
        400: {"model": ErrorResponse, "description": "Подтверждение не совпало с email"},
        404: {"model": ErrorResponse, "description": "Пользователь не найден"},
        409: {
            "model": ErrorResponse,
            "description": "Удаление себя или последнего администратора",
        },
    },
)
def delete_user(
    user_id: Annotated[int, Path(ge=1)],
    body: DeleteUserRequest,
    response: Response,
    actor: AdminPrincipal,
    service: UserServiceDep,
) -> DeletedUserResponse:
    deleted = service.delete_user(actor, user_id, confirmation=body.confirmation)
    response.headers.update(NO_STORE)
    return DeletedUserResponse(
        user_id=deleted.user_id,
        email=deleted.email,
        full_name=deleted.full_name,
        revoked_sessions=deleted.revoked_sessions,
        removed_roles=deleted.removed_roles,
    )
