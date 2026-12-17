"""Публичный контракт `/api/v1/auth/*` (D60–D62).

Токен сессии в тело ответа не попадает никогда — только в `Set-Cookie`. Внутренние
идентификаторы, хэши и причины отказа наружу не отдаются.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field

from app.services.auth.emails import MAX_EMAIL_LENGTH, normalize_email

OTP_PATTERN = r"^\d{6}$"


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


Email = Annotated[
    str,
    Field(min_length=3, max_length=MAX_EMAIL_LENGTH + 64, examples=["user@example.com"]),
    AfterValidator(normalize_email),
]


class AuthRequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RequestCodeRequest(AuthRequestModel):
    email: Email


class VerifyCodeRequest(AuthRequestModel):
    email: Email
    code: Annotated[
        str,
        BeforeValidator(_strip),
        Field(pattern=OTP_PATTERN, description="Шесть цифр из письма", examples=["123456"]),
    ]


class AuthResponseModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class AcceptedResponse(AuthResponseModel):
    status: Literal["accepted"]


class AuthUser(AuthResponseModel):
    email: str
    full_name: str | None
    roles: list[str] = Field(description="Коды ролей, по алфавиту", examples=[["USER"]])


class SessionResponse(AuthResponseModel):
    user: AuthUser
    expires_at: datetime = Field(description="Окончание сессии, UTC; не продлевается")
