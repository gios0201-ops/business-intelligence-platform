/**
 * HTTP-клиент API. Все запросы идут на тот же origin (`/api/...` через Nginx):
 * адреса backend, порты и хосты во frontend не задаются.
 *
 * Сессия — HttpOnly-cookie backend. Клиент её не читает и не пишет; `credentials: 'same-origin'`
 * указан явно, чтобы из кода было видно: браузер сам отправляет cookie только своему origin.
 *
 * Изменяющие запросы (POST / PUT / PATCH / DELETE) автоматически получают заголовок
 * `X-CSRF-Protection: 1` (D71). Заголовок `Origin` ставит браузер; клиент его не задаёт.
 * Загрузка файла (`postForm`) идёт тем же путём: multipart-тело с границей формирует браузер.
 */

import type { ApiErrorCode, ApiErrorIssue } from './types';

export type ApiErrorKind = 'domain' | 'validation' | 'http' | 'network' | 'invalid_response';

/** Заголовок защиты от CSRF: backend требует его у каждого изменяющего запроса. */
export const CSRF_HEADER = 'X-CSRF-Protection';
const UNSAFE_METHODS: ReadonlySet<string> = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

const DOMAIN_CODES: readonly ApiErrorCode[] = [
  'MAIL_UNAVAILABLE',
  'AUTH_REQUIRED',
  'RATE_LIMITED',
  'FORBIDDEN',
  'CSRF_FAILED',
  'INVALID_OR_EXPIRED_CODE',
  'USER_NOT_FOUND',
  'USER_ALREADY_EXISTS',
  'EMAIL_DOMAIN_NOT_ALLOWED',
  'CANNOT_MODIFY_SELF_ACCESS',
  'CANNOT_DELETE_SELF',
  'DELETE_CONFIRMATION_MISMATCH',
  'LAST_ACTIVE_ADMIN_REQUIRED',
  'IMPORT_NOT_FOUND',
  'IMPORT_INVALID_STATE',
  'IMPORT_FILE_TOO_LARGE',
  'IMPORT_FILE_TYPE_UNSUPPORTED',
  'IMPORT_FILE_REJECTED',
  'IMPORT_DUPLICATE',
  'IMPORT_HAS_ERRORS',
  'IMPORT_APPLY_NOT_ALLOWED',
  'IMPORT_ROLLBACK_NOT_ALLOWED',
  'IMPORT_ACTIVATION_NOT_ALLOWED',
  'IMPORT_PERIODS_OUT_OF_SCOPE',
  'IMPORT_FILE_UNAVAILABLE',
  'IMPORT_CANCEL_NOT_ALLOWED',
  'PERIOD_CLOSED',
  'PERIOD_NOT_FOUND',
  'PERIOD_STATUS_CONFLICT',
  'OPENING_BALANCE_NOT_FOUND',
  'OPENING_BALANCE_NOT_ACTIVE',
  'PLAN_VERSION_NOT_FOUND',
  'PLAN_VERSION_NOT_READY',
  'YEAR_NOT_AVAILABLE',
  'DIMENSION_NOT_AVAILABLE',
  'LIMIT_ARTICLE_NOT_FOUND',
  'GGE_GROUP_NOT_FOUND',
  'DATA_STATE_INCONSISTENT',
  'INTERNAL_ERROR',
];

export interface ApiErrorOptions {
  code?: ApiErrorCode;
  status?: number;
  /** `IMPORT_DUPLICATE`: существующая загрузка того же файла. */
  batchId?: number;
  /** Отказ приёма файла: замечания проверки (без исходных значений ячеек). */
  issues?: ApiErrorIssue[];
}

/**
 * Ошибка запроса к API. Сообщение backend наружу не передаётся: UI показывает понятный текст по
 * коду. Из тела берутся только структурные поля отдельных кодов — `batch_id` и `issues`.
 */
export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly code: ApiErrorCode | null;
  readonly status: number | null;
  readonly batchId: number | null;
  readonly issues: readonly ApiErrorIssue[];

  constructor(kind: ApiErrorKind, options: ApiErrorOptions = {}) {
    super(`API request failed: ${kind}${options.code ? ` (${options.code})` : ''}`);
    this.name = 'ApiError';
    this.kind = kind;
    this.code = options.code ?? null;
    this.status = options.status ?? null;
    this.batchId = options.batchId ?? null;
    this.issues = options.issues ?? [];
  }
}

export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

export type QueryParams = Record<string, string | number | null | undefined | readonly string[]>;

export function buildUrl(path: string, params: QueryParams): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined) {
      continue;
    }
    // Список значений уходит повторяющимся параметром (`?periods=2026-04&periods=2026-05`):
    // так его принимает FastAPI.
    if (Array.isArray(value)) {
      for (const item of value) {
        query.append(key, item);
      }
    } else {
      query.set(key, String(value));
    }
  }
  const search = query.toString();
  return search ? `${path}?${search}` : path;
}

function errorObject(body: unknown): Record<string, unknown> | null {
  if (typeof body !== 'object' || body === null || !('error' in body)) {
    return null;
  }
  const error = (body as { error: unknown }).error;
  return typeof error === 'object' && error !== null ? (error as Record<string, unknown>) : null;
}

function domainCode(body: unknown): ApiErrorCode | null {
  const code = errorObject(body)?.code;
  return DOMAIN_CODES.find((known) => known === code) ?? null;
}

function textOrNull(value: unknown): string | null {
  return typeof value === 'string' ? value : null;
}

function errorDetails(body: unknown): Pick<ApiErrorOptions, 'batchId' | 'issues'> {
  const error = errorObject(body);
  const batchId = error?.batch_id;
  const issues = Array.isArray(error?.issues)
    ? error.issues.flatMap((item: unknown): ApiErrorIssue[] => {
        if (typeof item !== 'object' || item === null) {
          return [];
        }
        const issue = item as Record<string, unknown>;
        if (typeof issue.code !== 'string' || typeof issue.message !== 'string') {
          return [];
        }
        return [
          {
            code: issue.code,
            message: issue.message,
            sheet: textOrNull(issue.sheet),
            row: typeof issue.row === 'number' ? issue.row : null,
            column: textOrNull(issue.column),
          },
        ];
      })
    : undefined;
  return {
    batchId: typeof batchId === 'number' && Number.isInteger(batchId) ? batchId : undefined,
    issues,
  };
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

interface RequestOptions {
  method: HttpMethod;
  body?: unknown;
  signal?: AbortSignal;
  accept?: string;
}

/** Выполняет запрос; отмена пробрасывается как `AbortError`, отказ сервера и сети — `ApiError`. */
async function send(
  url: string,
  { method, body, signal, accept = 'application/json' }: RequestOptions,
): Promise<Response> {
  const headers: Record<string, string> = { Accept: accept };
  const isForm = body instanceof FormData;
  // Для FormData Content-Type с границей multipart выставляет браузер.
  if (body !== undefined && !isForm) {
    headers['Content-Type'] = 'application/json';
  }
  if (UNSAFE_METHODS.has(method)) {
    headers[CSRF_HEADER] = '1';
  }
  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
      credentials: 'same-origin',
      signal,
    });
  } catch (error) {
    if (isAbortError(error)) {
      throw error;
    }
    throw new ApiError('network');
  }

  if (!response.ok) {
    const errorBody = await readJson(response);
    const code = domainCode(errorBody);
    if (code) {
      throw new ApiError('domain', { code, status: response.status, ...errorDetails(errorBody) });
    }
    throw new ApiError(response.status === 422 ? 'validation' : 'http', { status: response.status });
  }
  return response;
}

async function jsonBody<T>(response: Response): Promise<T> {
  const body = await readJson(response);
  if (body === null) {
    throw new ApiError('invalid_response', { status: response.status });
  }
  return body as T;
}

/** GET JSON-ресурса. */
export async function getJson<T>(path: string, params: QueryParams, signal?: AbortSignal): Promise<T> {
  return jsonBody<T>(await send(buildUrl(path, params), { method: 'GET', signal }));
}

/** POST с JSON-телом и JSON-ответом. */
export async function postJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  return jsonBody<T>(await send(path, { method: 'POST', body, signal }));
}

/** DELETE с JSON-телом и JSON-ответом. */
export async function deleteJson<T>(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  return jsonBody<T>(await send(path, { method: 'DELETE', body, signal }));
}

/** PUT с JSON-телом и JSON-ответом. */
export async function putJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  return jsonBody<T>(await send(path, { method: 'PUT', body, signal }));
}

/** PATCH с JSON-телом и JSON-ответом. */
export async function patchJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  return jsonBody<T>(await send(path, { method: 'PATCH', body, signal }));
}

/** POST multipart-формы (загрузка файла) с JSON-ответом. */
export async function postForm<T>(path: string, form: FormData, signal?: AbortSignal): Promise<T> {
  return jsonBody<T>(await send(path, { method: 'POST', body: form, signal }));
}

export interface DownloadedFile {
  blob: Blob;
  /** Имя из `Content-Disposition` backend; `null`, если заголовка нет. */
  fileName: string | null;
}

const FILE_NAME = /filename="([^"\\/]+)"/;
const UTF8_FILE_NAME = /filename\*=UTF-8''([^;]+)/i;

function downloadedFileName(disposition: string): string | null {
  const encoded = UTF8_FILE_NAME.exec(disposition)?.[1];
  if (encoded) {
    try {
      const decoded = decodeURIComponent(encoded.trim());
      if (decoded && !/[\\/\x00-\x1f\x7f]/.test(decoded)) {
        return decoded;
      }
    } catch {
      // Повреждённый filename* не отменяет безопасное ASCII-имя из filename.
    }
  }
  return FILE_NAME.exec(disposition)?.[1] ?? null;
}

/** GET файла (например, шаблона или выгрузки) тем же клиентом: отказ — обычный `ApiError`. */
export async function getFile(
  path: string,
  params: QueryParams = {},
  signal?: AbortSignal,
): Promise<DownloadedFile> {
  const response = await send(buildUrl(path, params), { method: 'GET', signal, accept: '*/*' });
  const disposition = response.headers.get('Content-Disposition') ?? '';
  return { blob: await response.blob(), fileName: downloadedFileName(disposition) };
}

/** POST без тела и без содержимого ответа (например, 204). */
export async function postEmpty(path: string, signal?: AbortSignal): Promise<void> {
  await send(path, { method: 'POST', signal });
}
