/**
 * API «Справки» (2.5E): только чтение. Итоги, состав и доли считает backend по тем же данным,
 * что Dashboard за тот же период (D143); frontend их только показывает (D54).
 */

import { ApiError, getFile, getJson, type DownloadedFile } from './client';
import type { DashboardPeriod } from './dashboard';
import type { ReferenceResponse } from './types';

export const REFERENCE_ENDPOINT = '/api/v1/reference';
export const REFERENCE_EXPORT_ENDPOINT = '/api/v1/reference/export';

/** Справка выбирается только периодом: фильтра справочника у неё нет — состав всегда полный. */
export type ReferencePeriod = Pick<
  DashboardPeriod,
  'year' | 'month' | 'quarter' | 'periodFrom' | 'periodTo'
>;

export type ReferenceFetcher = (
  period: ReferencePeriod,
  signal?: AbortSignal,
) => Promise<ReferenceResponse>;
export type ReferenceExporter = (
  period: ReferencePeriod,
  signal?: AbortSignal,
) => Promise<DownloadedFile>;

function queryOf(period: ReferencePeriod) {
  return {
    year: period.year,
    month: period.month,
    quarter: period.quarter ?? null,
    period_from: period.periodFrom ?? null,
    period_to: period.periodTo ?? null,
  };
}

function looksLikeReference(body: unknown): body is ReferenceResponse {
  if (typeof body !== 'object' || body === null) {
    return false;
  }
  const value = body as Record<string, unknown>;
  return (
    typeof value.meta === 'object' &&
    value.meta !== null &&
    typeof value.income === 'object' &&
    value.income !== null &&
    typeof value.expenses === 'object' &&
    value.expenses !== null
  );
}

/** Справка за выбранный период: один запрос на выбор. */
export const fetchReference: ReferenceFetcher = async (period, signal) => {
  const body = await getJson<unknown>(REFERENCE_ENDPOINT, queryOf(period), signal);
  if (!looksLikeReference(body)) {
    throw new ApiError('invalid_response');
  }
  return body;
};

/** Выгрузка Справки в XLSX: файл строит backend из того же результата, что и ответ API. */
export const downloadReferenceExport: ReferenceExporter = (period, signal) =>
  getFile(REFERENCE_EXPORT_ENDPOINT, queryOf(period), signal);
