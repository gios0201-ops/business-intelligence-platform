"""Контракт `/api/v1/admin/users` (D73).

Идентификатор пользователя — существующий первичный ключ `app_user.user_id`: он не секрет и
используется только в Admin API. В ответах нет кодов, сессий, хэшей и данных аутентификации.
"""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictBool, model_validator

from app.api.v1.schemas.auth import Email

MAX_FULL_NAME_LENGTH = 200

AssignableRole = Literal["USER", "ADMIN"]


def _blank_to_none(value: object) -> object:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value


NameText = Annotated[str, Field(max_length=MAX_FULL_NAME_LENGTH)]
FullName = Annotated[
    NameText | None,
    BeforeValidator(_blank_to_none),
    Field(examples=["Имя Пользователя"]),
]
Roles = Annotated[
    list[AssignableRole],
    Field(max_length=len(("USER", "ADMIN")), description="Коды ролей; пустой список — без ролей"),
]


class AdminUser(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    id: int
    email: str
    full_name: str | None
    is_active: bool
    roles: list[str] = Field(description="Коды ролей по алфавиту", examples=[["USER"]])
    created_at: datetime
    last_login_at: datetime | None


class AdminUserList(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    items: list[AdminUser]
    total: int
    limit: int
    offset: int


class CreateUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    full_name: FullName = None
    roles: Roles


class DeleteUserRequest(BaseModel):
    """DELETE: подтверждение — email удаляемого пользователя, введённый человеком."""

    model_config = ConfigDict(extra="forbid")

    confirmation: Annotated[str, Field(min_length=1, max_length=320)] = Field(
        description="Email удаляемого пользователя: проверяется на сервере, а не только в UI"
    )


class DeletedUserResponse(BaseModel):
    """Что именно удалено: личность учётной записи остаётся только здесь и в аудите."""

    model_config = ConfigDict(strict=True, extra="forbid")

    user_id: int
    email: str
    full_name: str | None
    revoked_sessions: int = Field(description="Сколько сессий удалено вместе с учётной записью")
    removed_roles: int


class UpdateUserRequest(BaseModel):
    """PATCH: отсутствующее поле не меняется; `full_name: null` очищает имя. Email неизменяем."""

    model_config = ConfigDict(extra="forbid")

    full_name: FullName = None
    is_active: StrictBool | None = None
    roles: Roles | None = None

    @model_validator(mode="before")
    @classmethod
    def _explicit_null_only_for_name(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for field in ("is_active", "roles"):
                if field in data and data[field] is None:
                    raise ValueError(f"{field} must not be null")
        return data

    @model_validator(mode="after")
    def _at_least_one_field(self) -> "UpdateUserRequest":
        if not self.model_fields_set:
            raise ValueError("at least one field must be provided")
        return self
