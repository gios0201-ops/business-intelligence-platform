/**
 * Admin API версий плана (этап 12). Только для ADMIN. Активность версии — каноническое
 * состояние backend (`is_active`); frontend не выводит её из порядка загрузки или применения.
 */

import { ApiError, getJson, postJson } from './client';
import type { AdminPlanVersion, AdminPlanVersionList } from './types';

export const ADMIN_PLAN_VERSIONS_ENDPOINT = '/api/v1/admin/plan-versions';

function isVersion(body: unknown): body is AdminPlanVersion {
  if (typeof body !== 'object' || body === null) {
    return false;
  }
  const version = body as Record<string, unknown>;
  return (
    typeof version.id === 'number' &&
    typeof version.year === 'number' &&
    typeof version.code === 'string' &&
    typeof version.is_active === 'boolean' &&
    typeof version.can_activate === 'boolean' &&
    typeof version.coverage === 'object' &&
    version.coverage !== null
  );
}

/** Версии плана всех лет и годы календаря; год выбирается на странице. */
export async function getPlanVersions(signal?: AbortSignal): Promise<AdminPlanVersionList> {
  const body = await getJson<unknown>(ADMIN_PLAN_VERSIONS_ENDPOINT, {}, signal);
  if (
    typeof body !== 'object' ||
    body === null ||
    !Array.isArray((body as AdminPlanVersionList).years) ||
    !Array.isArray((body as AdminPlanVersionList).items) ||
    !(body as AdminPlanVersionList).items.every(isVersion)
  ) {
    throw new ApiError('invalid_response');
  }
  return body as AdminPlanVersionList;
}

/** Явная активация: Dashboard за год версии начинает использовать её план. */
export async function activatePlanVersion(id: number): Promise<AdminPlanVersion> {
  const body = await postJson<unknown>(`${ADMIN_PLAN_VERSIONS_ENDPOINT}/${id}/activate`, undefined);
  if (!isVersion(body)) {
    throw new ApiError('invalid_response');
  }
  return body;
}
