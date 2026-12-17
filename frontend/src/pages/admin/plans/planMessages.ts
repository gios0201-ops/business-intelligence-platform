/** Тексты раздела «Версии плана». Коды backend пользователю не показываются. */

import type { ApiError } from '../../../api/client';
import type { AdminPlanVersion } from '../../../api/types';
import { ADMIN_MESSAGES, adminErrorMessage } from '../messages';

export const PLAN_MESSAGES = {
  inUse: 'Используется',
  useVersion: 'Использовать эту версию',
  activate: 'Активировать',
  notReady: 'Сначала примените данные плана для этой версии.',
  incomplete: 'Версия содержит план не для всех месяцев года.',
  noData: 'Нет применённых данных',
  activeWithoutData: 'В активной версии нет применённых данных: план в Dashboard за этот год пуст.',
  noActive: 'Активная версия плана за этот год не выбрана: план в Dashboard не показывается.',
  noVersions: 'Версий плана за этот год нет. Загрузите план в разделе «Загрузка данных».',
  notFound: 'Версия плана не найдена. Обновите список.',
  loadFailed: 'Не удалось загрузить версии плана',
} as const;

export const PLAN_STATUS_LABELS: Readonly<Record<string, string>> = {
  ACTIVE: 'Активна',
  DRAFT: 'Черновик',
  ARCHIVED: 'Использовалась ранее',
};

export function planStatusLabel(status: string): string {
  return PLAN_STATUS_LABELS[status] ?? status;
}

/** Текст подтверждения: какая версия начнёт использоваться и какая перестанет. */
export function activationText(version: AdminPlanVersion, current: AdminPlanVersion | null): string {
  const start = `Dashboard за ${version.year} начнёт использовать план версии ${version.code}.`;
  return current
    ? `${start} Текущая активная версия ${current.code} перестанет использоваться.`
    : `${start} Сейчас активная версия плана за этот год не выбрана.`;
}

export function activatedMessage(version: AdminPlanVersion): string {
  return `Dashboard за ${version.year} использует план версии ${version.code}`;
}

export function planErrorMessage(error: ApiError): string {
  switch (error.code) {
    case 'PLAN_VERSION_NOT_READY':
      return PLAN_MESSAGES.notReady;
    case 'PLAN_VERSION_NOT_FOUND':
      return PLAN_MESSAGES.notFound;
    case 'CSRF_FAILED':
      return ADMIN_MESSAGES.csrf;
    default:
      return adminErrorMessage(error);
  }
}
