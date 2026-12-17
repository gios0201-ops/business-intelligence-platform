import type { ApiError } from '../api/client';

export const AUTH_MESSAGES = {
  mailUnavailable: 'Не удалось отправить письмо. Попробуйте ещё раз позже.',
  codeSent: 'Если адрес зарегистрирован в системе, код отправлен на указанную почту.',
  invalidCode: 'Код неверный или срок его действия истёк',
  rateLimited: 'Слишком много запросов. Попробуйте немного позже.',
  network: 'Не удалось связаться с сервером',
  unavailable: 'Сервис временно недоступен',
  sessionEnded: 'Сессия завершена. Войдите снова.',
  noAccess: 'У вашей учётной записи нет доступа к этому разделу.',
} as const;

/**
 * Понятный текст ошибки запроса входа. Сообщения backend не показываются: у каждого случая
 * стабильный текст, а причины отказа (неверный, истёкший, использованный код) не различаются.
 */
export function authErrorMessage(error: ApiError): string {
  if (error.code === 'MAIL_UNAVAILABLE') {
    return AUTH_MESSAGES.mailUnavailable;
  }
  if (error.kind === 'network') {
    return AUTH_MESSAGES.network;
  }
  if (error.code === 'INVALID_OR_EXPIRED_CODE') {
    return AUTH_MESSAGES.invalidCode;
  }
  // 429 отдаёт Nginx по адресу клиента (этап 13B): запрос не повторяется автоматически, и
  // сообщение не зависит от того, зарегистрирован ли адрес — anti-enumeration не нарушается.
  if (error.code === 'RATE_LIMITED' || error.status === 429) {
    return AUTH_MESSAGES.rateLimited;
  }
  return AUTH_MESSAGES.unavailable;
}
