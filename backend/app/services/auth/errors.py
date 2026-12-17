"""Ошибки аутентификации. Причина отказа наружу не раскрывается (D60, D63)."""


class AuthError(Exception):
    """Базовая ошибка аутентификации."""


class MailUnavailableError(AuthError):
    """Global mail infrastructure outage, independent of identity."""


class AuthRequiredError(AuthError):
    """Нет действующей сессии: cookie отсутствует, сессия истекла, отозвана или пользователь
    неактивен."""


class ForbiddenError(AuthError):
    """Сессия действительна, но у пользователя нет нужной роли."""


class InvalidOrExpiredCodeError(AuthError):
    """Код не подошёл: неверный, истёк, использован, попытки исчерпаны или пользователя нет."""


class ProvisioningError(AuthError):
    """Пользователя нельзя завести или изменить (например, домен не разрешён)."""
