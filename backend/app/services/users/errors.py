"""Ошибки управления пользователями. Каждая соответствует стабильному коду API."""


class UserManagementError(Exception):
    """Базовая ошибка управления пользователями."""


class UserNotFoundError(UserManagementError):
    """Пользователя с таким идентификатором нет."""


class UserAlreadyExistsError(UserManagementError):
    """Пользователь с таким email уже заведён."""


class EmailDomainNotAllowedError(UserManagementError):
    """Домен email не входит в AUTH_ALLOWED_DOMAINS (D18.b-1)."""


class CannotModifySelfAccessError(UserManagementError):
    """Администратор пытается отключить себя или снять с себя роль ADMIN."""


class LastActiveAdminRequiredError(UserManagementError):
    """Изменение оставило бы систему без активного администратора."""


class CannotDeleteSelfError(UserManagementError):
    """Администратор пытается удалить собственную учётную запись."""


class DeleteConfirmationMismatchError(UserManagementError):
    """Подтверждение удаления не совпадает с email удаляемого пользователя."""
