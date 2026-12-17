/**
 * Admin API начального остатка (фаза 2.2A). Только для ADMIN. Подтвердить можно только активную
 * загрузку остатка — backend проверяет это под блокировкой; `can_confirm` приходит готовым.
 */

import { ApiError, getJson, postJson } from './client';
import type { OpeningBalanceConfirmResult, OpeningBalanceOverview } from './types';

export const ADMIN_OPENING_BALANCE_ENDPOINT = '/api/v1/admin/opening-balance';

function isOverview(body: unknown): body is OpeningBalanceOverview {
  if (typeof body !== 'object' || body === null) {
    return false;
  }
  const overview = body as Record<string, unknown>;
  if (typeof overview.year !== 'number' || !Array.isArray(overview.years)) {
    return false;
  }
  const balance = overview.balance as Record<string, unknown> | null | undefined;
  return (
    balance === null ||
    (typeof balance === 'object' &&
      typeof balance.amount === 'string' &&
      typeof balance.batch_id === 'number' &&
      typeof balance.is_confirmed === 'boolean' &&
      typeof balance.can_confirm === 'boolean')
  );
}

/** Активный начальный остаток года (`balance = null` — остатка нет). */
export async function getOpeningBalance(year: number, signal?: AbortSignal): Promise<OpeningBalanceOverview> {
  const body = await getJson<unknown>(ADMIN_OPENING_BALANCE_ENDPOINT, { year }, signal);
  if (!isOverview(body)) {
    throw new ApiError('invalid_response');
  }
  return body;
}

/** Подтвердить значение загрузки `batchId`; причина обязательна. */
export async function confirmOpeningBalance(
  batchId: number,
  reason: string,
): Promise<OpeningBalanceConfirmResult> {
  const body = await postJson<unknown>(`${ADMIN_OPENING_BALANCE_ENDPOINT}/confirm`, {
    batch_id: batchId,
    reason,
  });
  if (!isOverview(body) || typeof (body as OpeningBalanceConfirmResult).changed !== 'boolean') {
    throw new ApiError('invalid_response');
  }
  return body as OpeningBalanceConfirmResult;
}
