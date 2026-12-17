import type { ApiError } from '../../api/client';
import { ALLOWED_EMAIL_DOMAINS } from '../../auth/emailPolicy';
import { authErrorMessage } from '../../auth/messages';

export const ADMIN_MESSAGES = {
  created: 'Пользователь создан. Он сможет войти по коду на email.',
  saved: 'Изменения сохранены',
  deactivated: 'Пользователь отключён, его сессии завершены.',
  activated: 'Пользователь включён. Для работы ему нужно войти по коду заново.',
  duplicate: 'Пользователь с таким email уже существует',
  domain: `Можно завести только адрес в доменах ${ALLOWED_EMAIL_DOMAINS.join(', ')}`,
  lastAdmin: 'В системе должен оставаться хотя бы один активный администратор.',
  selfAccess: 'Нельзя отключить собственную учётную запись или снять с себя роль администратора.',
  selfDisable: 'Нельзя отключить собственную учётную запись',
  selfAdmin: 'Нельзя снять с себя роль администратора',
  notFound: 'Пользователь не найден. Обновите список.',
  csrf: 'Не удалось подтвердить безопасность запроса. Обновите страницу и повторите.',
  validation: 'Проверьте введённые данные.',
  noRolesHint: 'Без ролей пользователь сможет войти, но не получит доступа к разделам.',
  deleted: 'Пользователь удалён. Загрузки и аудит сохранены.',
  selfDelete: 'Нельзя удалить собственную учётную запись',
  deleteConfirmation: 'Подтверждение не совпало с адресом пользователя.',
  deleteLastAdmin: 'Нельзя удалить последнего активного администратора.',
} as const;

/** Понятный текст ошибки Admin API; технические коды пользователю не показываются. */
export function adminErrorMessage(error: ApiError): string {
  switch (error.code) {
    case 'USER_ALREADY_EXISTS':
      return ADMIN_MESSAGES.duplicate;
    case 'EMAIL_DOMAIN_NOT_ALLOWED':
      return ADMIN_MESSAGES.domain;
    case 'LAST_ACTIVE_ADMIN_REQUIRED':
      return ADMIN_MESSAGES.lastAdmin;
    case 'CANNOT_MODIFY_SELF_ACCESS':
      return ADMIN_MESSAGES.selfAccess;
    case 'CANNOT_DELETE_SELF':
      return ADMIN_MESSAGES.selfDelete;
    case 'DELETE_CONFIRMATION_MISMATCH':
      return ADMIN_MESSAGES.deleteConfirmation;
    case 'USER_NOT_FOUND':
      return ADMIN_MESSAGES.notFound;
    case 'CSRF_FAILED':
      return ADMIN_MESSAGES.csrf;
    default:
      return error.kind === 'validation' ? ADMIN_MESSAGES.validation : authErrorMessage(error);
  }
}
