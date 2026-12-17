/**
 * API лимитов и ГГЭ (фаза 2.3C): только чтение. Все значения, статусы и проценты считает
 * backend; frontend их только показывает (D118–D123).
 */

import { ApiError, getFile, getJson, type DownloadedFile } from './client';
import type { GgeGroupDetail, LimitArticleDetail, LimitsReport } from './types';

export const LIMITS_ENDPOINT = '/api/v1/limits';
export const LIMITS_EXPORT_ENDPOINT = '/api/v1/limits/export';

/**
 * Дата актуальности BI (2.5E): месяц `гггг-мм`, по который показан факт лимитов. `null` —
 * ограничения нет, показан год целиком. Данные она не меняет: это параметр представления.
 */
export type AsOfPeriod = string | null;

export type LimitsFetcher = (
  year: number,
  asOf?: AsOfPeriod,
  signal?: AbortSignal,
) => Promise<LimitsReport>;
export type LimitArticleFetcher = (
  code: string,
  year: number,
  asOf?: AsOfPeriod,
  signal?: AbortSignal,
) => Promise<LimitArticleDetail>;
export type GgeGroupFetcher = (
  code: string,
  year: number,
  asOf?: AsOfPeriod,
  signal?: AbortSignal,
) => Promise<GgeGroupDetail>;
export type LimitsExporter = (
  year: number,
  asOf?: AsOfPeriod,
  signal?: AbortSignal,
) => Promise<DownloadedFile>;

function queryOf(year: number, asOf: AsOfPeriod | undefined) {
  return { year, as_of: asOf ?? null };
}

function isObject(body: unknown): body is Record<string, unknown> {
  return typeof body === 'object' && body !== null;
}

function looksLikeReport(body: unknown): body is LimitsReport {
  return (
    isObject(body) &&
    isObject(body.meta) &&
    typeof body.meta.available === 'boolean' &&
    Array.isArray(body.articles) &&
    Array.isArray(body.gge_groups)
  );
}

function looksLikeArticleDetail(body: unknown): body is LimitArticleDetail {
  return isObject(body) && isObject(body.meta) && isObject(body.article) && Array.isArray(body.months);
}

function looksLikeGroupDetail(body: unknown): body is GgeGroupDetail {
  return isObject(body) && isObject(body.meta) && isObject(body.group) && Array.isArray(body.members);
}

/** Сводка лимитов года: один запрос на выбранный год. */
export const fetchLimits: LimitsFetcher = async (year, asOf, signal) => {
  const body = await getJson<unknown>(LIMITS_ENDPOINT, queryOf(year, asOf), signal);
  if (!looksLikeReport(body)) {
    throw new ApiError('invalid_response');
  }
  return body;
};

/** Детализация статьи — только по требованию (открытие карточки). */
export const fetchLimitArticle: LimitArticleFetcher = async (code, year, asOf, signal) => {
  const body = await getJson<unknown>(
    `${LIMITS_ENDPOINT}/articles/${encodeURIComponent(code)}`,
    queryOf(year, asOf),
    signal,
  );
  if (!looksLikeArticleDetail(body)) {
    throw new ApiError('invalid_response');
  }
  return body;
};

/** Детализация группы ГГЭ — только по требованию. */
export const fetchGgeGroup: GgeGroupFetcher = async (code, year, asOf, signal) => {
  const body = await getJson<unknown>(
    `${LIMITS_ENDPOINT}/gge-groups/${encodeURIComponent(code)}`,
    queryOf(year, asOf),
    signal,
  );
  if (!looksLikeGroupDetail(body)) {
    throw new ApiError('invalid_response');
  }
  return body;
};

/** Выгрузка лимитов года в XLSX: файл строит backend из того же результата, что и сводку. */
export const downloadLimitsExport: LimitsExporter = (year, asOf, signal) =>
  getFile(LIMITS_EXPORT_ENDPOINT, queryOf(year, asOf), signal);
