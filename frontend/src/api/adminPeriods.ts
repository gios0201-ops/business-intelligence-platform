/**
 * Admin API периодов факта (фаза 2.1A). Только для ADMIN. Что можно закрыть или переоткрыть и
 * как изменится итог с начала года, решает backend; frontend эти правила не повторяет.
 */

import { ApiError, getJson, postJson } from './client';
import type {
  AdminPeriodList,
  DatasetType,
  PeriodActualizationDate,
  PeriodStatusChange,
} from './types';

export const ADMIN_PERIODS_ENDPOINT = '/api/v1/admin/periods';

export type PeriodAction = 'close' | 'reopen';

function isState(value: unknown): boolean {
  if (typeof value !== 'object' || value === null) {
    return false;
  }
  const state = value as Record<string, unknown>;
  return (
    typeof state.status === 'string' &&
    typeof state.can_close === 'boolean' &&
    typeof state.can_reopen === 'boolean'
  );
}

function isPeriodList(body: unknown): body is AdminPeriodList {
  if (typeof body !== 'object' || body === null) {
    return false;
  }
  const list = body as Record<string, unknown>;
  return (
    typeof list.year === 'number' &&
    Array.isArray(list.years) &&
    Array.isArray(list.items) &&
    list.items.every((item: unknown) => {
      if (typeof item !== 'object' || item === null) {
        return false;
      }
      const period = item as Record<string, unknown>;
      return typeof period.period === 'string' && isState(period.fin_fact) && isState(period.headcount_fact);
    })
  );
}

/** Статусы месяцев года; без года — год, который выберет backend (последний с данными). */
export async function getAdminPeriods(year: number | null, signal?: AbortSignal): Promise<AdminPeriodList> {
  const body = await getJson<unknown>(ADMIN_PERIODS_ENDPOINT, { year }, signal);
  if (!isPeriodList(body)) {
    throw new ApiError('invalid_response');
  }
  return body;
}

/** Закрыть (`OPEN → CLOSED`) или переоткрыть (`CLOSED → OPEN`) период набора; причина обязательна. */
export async function changePeriodStatus(
  action: PeriodAction,
  dataset: DatasetType,
  period: string,
  reason: string,
): Promise<PeriodStatusChange> {
  const path = `${ADMIN_PERIODS_ENDPOINT}/${dataset}/${encodeURIComponent(period)}/${action}`;
  const body = await postJson<unknown>(path, { reason });
  if (
    typeof body !== 'object' ||
    body === null ||
    typeof (body as PeriodStatusChange).changed !== 'boolean' ||
    typeof (body as PeriodStatusChange).to_status !== 'string'
  ) {
    throw new ApiError('invalid_response');
  }
  return body as PeriodStatusChange;
}

function isActualizationDate(body: unknown): body is PeriodActualizationDate {
  if (typeof body !== 'object' || body === null) {
    return false;
  }
  const result = body as Record<string, unknown>;
  return (
    typeof result.new_date === 'string' &&
    typeof result.changed === 'boolean' &&
    Array.isArray(result.selected_periods) &&
    typeof result.previous_dates === 'object' &&
    result.previous_dates !== null
  );
}

/**
 * Проставляет дату актуализации выбранным месяцам (2.5J).
 *
 * Набор данных не выбирается: дата принадлежит месяцу целиком. Это не загрузка и не
 * применение — меняется только отметка о том, на какую дату данные месяца считаются
 * актуальными; закрытый месяц переоткрывать не нужно.
 */
export async function setPeriodActualizationDate(
  periods: readonly string[],
  actualizationDate: string,
): Promise<PeriodActualizationDate> {
  const body = await postJson<unknown>(`${ADMIN_PERIODS_ENDPOINT}/actualization-date`, {
    periods: [...periods],
    actualization_date: actualizationDate,
  });
  if (!isActualizationDate(body)) {
    throw new ApiError('invalid_response');
  }
  return body;
}
