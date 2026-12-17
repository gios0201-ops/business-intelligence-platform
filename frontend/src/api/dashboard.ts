import { ApiError, getFile, getJson, type DownloadedFile } from './client';
import type { DashboardResponse, FactDetailsResponse, PeriodCatalog } from './types';

/** Единственный endpoint Dashboard: один запрос — все блоки по одному снимку данных (D50). */
export const DASHBOARD_ENDPOINT = '/api/v1/dashboard';
export const DASHBOARD_EXPORT_ENDPOINT = '/api/v1/dashboard/export';
export const FINANCE_DETAILS_ENDPOINT = '/api/v1/finance/details';
export const PERIODS_ENDPOINT = '/api/v1/periods';

/**
 * Выбор данных: период (месяц, квартал или «весь год») и фильтр справочника.
 *
 * `month` и `quarter` взаимоисключающие — backend на оба сразу отвечает 422. Отсутствующие
 * параметры не уходят в адрес запроса, поэтому старый запрос `year` + `month` не меняется.
 */
export interface DashboardPeriod {
  year: number;
  /** Месяц 1–12; `null` — квартал или режим «Весь год» (YTD). */
  month: number | null;
  /** Квартал 1–4; `null` — режим не квартальный. */
  quarter?: number | null;
  /**
   * Границы выбранного диапазона месяцев `гггг-мм` одного года (режим RANGE, 2.5C).
   * Заполнены только вместе и только когда ни месяц, ни квартал не выбраны.
   */
  periodFrom?: string | null;
  periodTo?: string | null;
  /** Код группы статей; `null` — без фильтра. */
  group?: string | null;
  /** Код категории; `null` — без фильтра. */
  category?: string | null;
  /**
   * Период сравнения, выбранный пользователем: год и месяц (для месяца) или год и квартал
   * (для квартала). Всё `null` — сравнение с предыдущим периодом, как раньше.
   */
  compareYear?: number | null;
  compareMonth?: number | null;
  compareQuarter?: number | null;
}

export type DashboardFetcher = (
  period: DashboardPeriod,
  signal?: AbortSignal,
) => Promise<DashboardResponse>;

function queryOf(period: DashboardPeriod) {
  return {
    year: period.year,
    month: period.month,
    quarter: period.quarter ?? null,
    period_from: period.periodFrom ?? null,
    period_to: period.periodTo ?? null,
    group: period.group ?? null,
    category: period.category ?? null,
  };
}

/** Dashboard и выгрузка: выбор данных плюс выбранный период сравнения, если он есть. */
function comparedQueryOf(period: DashboardPeriod) {
  const selected = period.compareMonth != null || period.compareQuarter != null;
  return {
    ...queryOf(period),
    compare_year: selected ? (period.compareYear ?? period.year) : null,
    compare_month: period.compareMonth ?? null,
    compare_quarter: period.compareQuarter ?? null,
  };
}

function looksLikeDashboard(body: unknown): body is DashboardResponse {
  return (
    typeof body === 'object' &&
    body !== null &&
    'meta' in body &&
    'finance_summary' in body &&
    'headcount' in body
  );
}

export const fetchDashboard: DashboardFetcher = async (period, signal) => {
  const body = await getJson<unknown>(DASHBOARD_ENDPOINT, comparedQueryOf(period), signal);
  if (!looksLikeDashboard(body)) {
    throw new ApiError('invalid_response');
  }
  return body;
};

/** Страница детализации: размер и смещение задаёт вызывающий, всего строк считает backend. */
export interface FactDetailsParams extends DashboardPeriod {
  limit: number;
  offset: number;
}

export type FactDetailsFetcher = (
  params: FactDetailsParams,
  signal?: AbortSignal,
) => Promise<FactDetailsResponse>;

function looksLikeDetails(body: unknown): body is FactDetailsResponse {
  return (
    typeof body === 'object' &&
    body !== null &&
    'rows' in body &&
    'total_rows' in body &&
    Array.isArray((body as { rows: unknown }).rows)
  );
}

export const fetchFinanceDetails: FactDetailsFetcher = async (params, signal) => {
  const body = await getJson<unknown>(
    FINANCE_DETAILS_ENDPOINT,
    { ...queryOf(params), limit: params.limit, offset: params.offset },
    signal,
  );
  if (!looksLikeDetails(body)) {
    throw new ApiError('invalid_response');
  }
  return body;
};

/** Выгрузка текущего среза в XLSX. Имя файла задаёт backend заголовком `Content-Disposition`. */
export function downloadDashboardExport(
  period: DashboardPeriod,
  signal?: AbortSignal,
): Promise<DownloadedFile> {
  return getFile(DASHBOARD_EXPORT_ENDPOINT, comparedQueryOf(period), signal);
}

function looksLikeCatalog(body: unknown): body is PeriodCatalog {
  return (
    typeof body === 'object' &&
    body !== null &&
    'years' in body &&
    Array.isArray((body as { years: unknown }).years)
  );
}

/** Календарь периодов с состоянием факта — для выбора периода сравнения. */
export async function fetchPeriodCatalog(signal?: AbortSignal): Promise<PeriodCatalog> {
  const body = await getJson<unknown>(PERIODS_ENDPOINT, {}, signal);
  if (!looksLikeCatalog(body)) {
    throw new ApiError('invalid_response');
  }
  return body;
}
