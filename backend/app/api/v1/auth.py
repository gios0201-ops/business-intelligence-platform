# Modified for the Nova BI demo edition. See NOTICE.
"""`/api/v1/auth/*` — вход по одноразовому коду и серверная сессия (D60–D62).

Регистрации нет. `request-code` отвечает одинаково для любого корректного email, код
отправляется в фоне после ответа. Токен сессии передаётся только через cookie.
"""

from collections.abc import Callable
from typing import Annotated, Final

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status

from app.api.v1.errors import NO_STORE
from app.api.v1.schemas.auth import (
    AcceptedResponse,
    AuthUser,
    RequestCodeRequest,
    SessionResponse,
    VerifyCodeRequest,
)
from app.api.v1.schemas.errors import ErrorResponse
from app.api.v1.security import (
    AuthServiceDep,
    SettingsDep,
    clear_session_cookie,
    get_mail_circuit,
    get_mail_probe,
    get_otp_sender,
    require_authenticated_user,
    session_token_from,
    set_session_cookie,
)
from app.services.auth.errors import ForbiddenError, MailUnavailableError
from app.services.auth.mail_health import MailCircuit
from app.services.auth.senders import OtpSender, deliver_code
from app.services.auth.service import AuthPrincipal

router = APIRouter(prefix="/auth", tags=["auth"])

CSRF_RESPONSE: Final[dict[int | str, dict[str, object]]] = {
    403: {
        "model": ErrorResponse,
        "description": "Проверка происхождения запроса (CSRF) не пройдена",
    }
}


def _session_response(principal: AuthPrincipal) -> SessionResponse:
    return SessionResponse(
        user=AuthUser(
            email=principal.email,
            full_name=principal.full_name,
            roles=sorted(principal.roles),
        ),
        expires_at=principal.session_expires_at,
    )


@router.post(
    "/request-code",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AcceptedResponse,
    summary="Запросить код входа",
    description=(
        "Ответ одинаков для любого корректного email: существует ли пользователь, активен ли "
        "он, разрешён ли домен и не превышен ли лимит запросов, наружу не раскрывается. "
        "Код получает только заведённый активный пользователь."
    ),
    responses={**CSRF_RESPONSE, 503: {"model": ErrorResponse, "description": "Global mail outage"}},
)
def request_code(
    body: RequestCodeRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    service: AuthServiceDep,
    sender: Annotated[OtpSender, Depends(get_otp_sender)],
    circuit: Annotated[MailCircuit | None, Depends(get_mail_circuit)],
    probe: Annotated[Callable[[], None], Depends(get_mail_probe)],
) -> AcceptedResponse:
    if circuit is not None and not circuit.available(probe):
        raise MailUnavailableError
    pending = service.request_code(body.email)
    if pending is not None:
        # Отправка после ответа: время ответа не зависит от почтового сервера.
        background_tasks.add_task(
            deliver_code, sender, pending.email, pending.code, pending.expires_in, circuit
        )
    response.headers.update(NO_STORE)
    return AcceptedResponse(status="accepted")


@router.post(
    "/verify-code",
    response_model=SessionResponse,
    summary="Войти по коду",
    description=(
        "При успехе открывает сессию фиксированной длительности и устанавливает HttpOnly cookie. "
        "Любой отказ — один и тот же ответ 401 `INVALID_OR_EXPIRED_CODE`."
    ),
    responses={
        **CSRF_RESPONSE,
        401: {"model": ErrorResponse, "description": "Неверный или истёкший код"},
    },
)
def verify_code(
    body: VerifyCodeRequest,
    request: Request,
    response: Response,
    settings: SettingsDep,
    service: AuthServiceDep,
) -> SessionResponse:
    result = service.verify_code(
        body.email, body.code, user_agent=request.headers.get("user-agent")
    )
    set_session_cookie(
        response, settings, result.session_token, result.principal.session_expires_at
    )
    response.headers.update(NO_STORE)
    return _session_response(result.principal)


@router.get(
    "/me",
    response_model=SessionResponse,
    summary="Текущий пользователь",
    responses={401: {"model": ErrorResponse, "description": "Нет действующей сессии"}},
)
def read_me(
    response: Response,
    principal: Annotated[AuthPrincipal, Depends(require_authenticated_user)],
) -> SessionResponse:
    response.headers.update(NO_STORE)
    return _session_response(principal)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Выйти",
    description="Отзывает сессию на сервере и удаляет cookie. Повторный вызов безопасен.",
    responses=CSRF_RESPONSE,
)
def logout(request: Request, settings: SettingsDep, service: AuthServiceDep) -> Response:
    token = session_token_from(request, settings)
    if token is not None:
        service.logout(token)
    response = Response(status_code=status.HTTP_204_NO_CONTENT, headers=NO_STORE)
    clear_session_cookie(response, settings)
    return response


@router.post("/demo", summary="Локальный демодоступ к отчётам", include_in_schema=False)
def login_demo(
    response: Response, settings: SettingsDep, service: AuthServiceDep
) -> SessionResponse:
    result = service.demo_login()
    if result is None:
        raise ForbiddenError
    set_session_cookie(
        response, settings, result.session_token, result.principal.session_expires_at
    )
    response.headers.update(NO_STORE)
    return _session_response(result.principal)
