# Modified for the Nova BI demo edition. See NOTICE.
"""Зависимости аутентификации и ролей для маршрутов API (D63).

* `require_authenticated_user` — действующая сессия из cookie, иначе 401 `AUTH_REQUIRED`;
* `require_role(...)` — действующая сессия и хотя бы одна из ролей, иначе 403 `FORBIDDEN`.

Обхода для разработки нет: без сессии защищённые маршруты недоступны в любом окружении.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request, Response
from sqlalchemy import Engine

from app.core.config import Settings, get_settings
from app.core.database import get_engine
from app.demo import demo_enabled
from app.services.auth.errors import AuthRequiredError, ForbiddenError
from app.services.auth.mail_health import MAIL_CIRCUIT, MailCircuit
from app.services.auth.senders import OtpSender, SmtpOtpSender, build_otp_sender
from app.services.auth.service import AuthPrincipal, AuthService

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_auth_service(
    engine: Annotated[Engine, Depends(get_engine)], settings: SettingsDep
) -> AuthService:
    return AuthService(engine, settings)


def get_otp_sender(settings: SettingsDep) -> OtpSender:
    return build_otp_sender(settings)


def get_mail_circuit(settings: SettingsDep) -> MailCircuit | None:
    return MAIL_CIRCUIT if settings.auth_mail_provider == "smtp" else None


def get_mail_probe(
    sender: Annotated[OtpSender, Depends(get_otp_sender)], settings: SettingsDep
) -> Callable[[], None]:
    if isinstance(sender, SmtpOtpSender):
        return sender.probe
    if settings.auth_mail_provider == "smtp":
        return SmtpOtpSender(settings).probe
    return lambda: None


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def session_token_from(request: Request, settings: Settings) -> str | None:
    return request.cookies.get(settings.auth_cookie_name) or None


def require_authenticated_user(
    request: Request, settings: SettingsDep, service: AuthServiceDep
) -> AuthPrincipal:
    token = session_token_from(request, settings)
    principal = service.authenticate(token) if token is not None else None
    if principal is None:
        raise AuthRequiredError
    if principal.email == "economist@nova.test" and demo_enabled(settings):
        path = request.scope["path"]
        if path.startswith("/api/v1/admin/") and path.split("/")[4] not in {
            "imports",
            "periods",
            "plan-versions",
            "opening-balance",
        }:
            raise ForbiddenError
    return principal


def require_role(*roles: str) -> Callable[..., AuthPrincipal]:
    allowed = frozenset(roles)

    def dependency(
        principal: Annotated[AuthPrincipal, Depends(require_authenticated_user)],
    ) -> AuthPrincipal:
        if not principal.has_any_role(allowed):
            raise ForbiddenError
        return principal

    return dependency


def set_session_cookie(
    response: Response, settings: Settings, token: str, expires_at: datetime
) -> None:
    # Host-only cookie: без Domain; токен недоступен JavaScript и не уходит в ответ JSON.
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        max_age=settings.auth_session_ttl_seconds,
        expires=expires_at,
        path="/",
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/",
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite="lax",
    )
