/**
 * Admin API загрузки данных (этап 11). Только для ADMIN; права, CSRF и правила workflow
 * проверяет backend. Загрузка файла только проверяет его — применение отдельным запросом.
 */

import {
  ApiError,
  deleteJson,
  getFile,
  getJson,
  postForm,
  postJson,
  type DownloadedFile,
} from './client';
import type {
  ActivationPreview,
  ActivationResult,
  CancellationResult,
  DatasetType,
  ImportCatalog,
  ImportDetails,
  ImportList,
  ImportStatus,
  RollbackPreview,
  UploadImportBody,
} from './types';

export const ADMIN_IMPORTS_ENDPOINT = '/api/v1/admin/imports';
export const ADMIN_IMPORTS_PAGE_SIZE = 20;

export interface ImportListQuery {
  limit: number;
  offset: number;
  datasetType?: DatasetType | null;
  status?: ImportStatus | null;
  year?: number | null;
}

function isRecord(body: unknown): body is Record<string, unknown> {
  return typeof body === 'object' && body !== null;
}

function isListItem(body: unknown): boolean {
  return (
    isRecord(body) &&
    typeof body.batch_id === 'number' &&
    typeof body.dataset_type === 'string' &&
    typeof body.status === 'string' &&
    isRecord(body.counts)
  );
}

function checkedDetails(body: unknown): ImportDetails {
  if (
    !isListItem(body) ||
    !isRecord(body) ||
    typeof body.can_apply !== 'boolean' ||
    typeof body.can_rollback !== 'boolean' ||
    !Array.isArray(body.issues) ||
    !Array.isArray(body.replaced_versions) ||
    !Array.isArray(body.closed_periods) ||
    !Array.isArray(body.active_periods)
  ) {
    throw new ApiError('invalid_response');
  }
  return body as unknown as ImportDetails;
}

export async function listImports(query: ImportListQuery, signal?: AbortSignal): Promise<ImportList> {
  const body = await getJson<unknown>(
    ADMIN_IMPORTS_ENDPOINT,
    {
      limit: query.limit,
      offset: query.offset,
      dataset_type: query.datasetType ?? null,
      status: query.status ?? null,
      year: query.year ?? null,
    },
    signal,
  );
  if (
    !isRecord(body) ||
    !Array.isArray(body.items) ||
    typeof body.total !== 'number' ||
    !body.items.every(isListItem)
  ) {
    throw new ApiError('invalid_response');
  }
  return body as unknown as ImportList;
}

export async function getImport(batchId: number, signal?: AbortSignal): Promise<ImportDetails> {
  return checkedDetails(await getJson<unknown>(`${ADMIN_IMPORTS_ENDPOINT}/${batchId}`, {}, signal));
}

/** Оригинал загрузки; скачивание не применяет данные и не меняет активную версию. */
export async function downloadImportFile(batchId: number): Promise<DownloadedFile> {
  return getFile(`${ADMIN_IMPORTS_ENDPOINT}/${batchId}/file`);
}

export async function getImportCatalog(signal?: AbortSignal): Promise<ImportCatalog> {
  const body = await getJson<unknown>(`${ADMIN_IMPORTS_ENDPOINT}/datasets`, {}, signal);
  if (
    !isRecord(body) ||
    !Array.isArray(body.datasets) ||
    !Array.isArray(body.plan_versions) ||
    typeof body.max_file_size_bytes !== 'number'
  ) {
    throw new ApiError('invalid_response');
  }
  return body as unknown as ImportCatalog;
}

/** Загрузка и проверка файла. Данные не применяются. */
export async function uploadImport(upload: UploadImportBody): Promise<ImportDetails> {
  const form = new FormData();
  form.append('dataset_type', upload.datasetType);
  if (upload.planVersionCode !== undefined && upload.planVersionName !== undefined) {
    form.append('plan_version_code', upload.planVersionCode);
    form.append('plan_version_name', upload.planVersionName);
  }
  if (upload.year !== undefined) {
    form.append('year', String(upload.year));
  }
  form.append('file', upload.file, upload.file.name);
  return checkedDetails(await postForm<unknown>(ADMIN_IMPORTS_ENDPOINT, form));
}

/**
 * Применяет проверенную загрузку. `periods` — месяцы актуализации: остальные месяцы
 * остаются на своих версиях. Без них применяется вся область файла, как раньше.
 */
/** Актуализация: месяцы файла, которые получают новую версию (2.5C). */
export interface ActualizationRequest {
  periods?: readonly string[];
}

/**
 * Применяет проверенную загрузку. Дату актуализации выбранных месяцев ставит сам backend по
 * серверному времени успешного применения (2.5K) — здесь её не передают.
 */
export async function applyImport(
  batchId: number,
  request: ActualizationRequest = {},
): Promise<ImportDetails> {
  return checkedDetails(
    await postJson<unknown>(
      `${ADMIN_IMPORTS_ENDPOINT}/${batchId}/apply`,
      request.periods === undefined ? undefined : { periods: [...request.periods] },
    ),
  );
}

/** Удаляет оригинал файла загрузки из хранилища; данные и история остаются. */
export async function deleteImportFile(
  batchId: number,
): Promise<{ changed: boolean; details: ImportDetails }> {
  const body = await deleteJson<unknown>(`${ADMIN_IMPORTS_ENDPOINT}/${batchId}/file`);
  if (!isRecord(body) || typeof body.changed !== 'boolean' || !isRecord(body.details)) {
    throw new ApiError('invalid_response');
  }
  return { changed: body.changed, details: checkedDetails(body.details) };
}

export async function rollbackImport(batchId: number, reason: string): Promise<ImportDetails> {
  return checkedDetails(
    await postJson<unknown>(`${ADMIN_IMPORTS_ENDPOINT}/${batchId}/rollback`, { reason }),
  );
}

/**
 * Что сделает откат: какая версия станет активной в каждом периоде. Только чтение — версию
 * выбирает та же логика backend, что и сам откат; клиент ничего не вычисляет.
 */
export async function getRollbackPreview(
  batchId: number,
  signal?: AbortSignal,
): Promise<RollbackPreview> {
  const body = await getJson<unknown>(`${ADMIN_IMPORTS_ENDPOINT}/${batchId}/rollback-preview`, {}, signal);
  if (
    !isRecord(body) ||
    typeof body.can_rollback !== 'boolean' ||
    !Array.isArray(body.periods)
  ) {
    throw new ApiError('invalid_response');
  }
  return body as unknown as RollbackPreview;
}

/**
 * Что сделает активация версии: где она станет активной и что вытеснит. Только чтение —
 * scope и запреты считает backend той же логикой, что и сама активация (2.5B).
 */
export async function getActivationPreview(
  batchId: number,
  periods?: readonly string[],
  signal?: AbortSignal,
): Promise<ActivationPreview> {
  // Выбор периодов уходит канонически — списком месяцев `гггг-мм` (2.5C). Без него backend
  // берёт весь scope версии, как раньше.
  const query = periods === undefined ? {} : { periods: [...periods] };
  const body = await getJson<unknown>(
    `${ADMIN_IMPORTS_ENDPOINT}/${batchId}/activation-preview`,
    query,
    signal,
  );
  if (!isRecord(body) || typeof body.can_activate !== 'boolean' || !Array.isArray(body.periods)) {
    throw new ApiError('invalid_response');
  }
  return body as unknown as ActivationPreview;
}

/** Сделать сохранённую версию активной: файл повторно не загружается. */
export async function activateImport(
  batchId: number,
  periods?: readonly string[],
): Promise<ActivationResult> {
  const body = await postJson<unknown>(
    `${ADMIN_IMPORTS_ENDPOINT}/${batchId}/activate`,
    periods === undefined ? undefined : { periods: [...periods] },
  );
  if (!isRecord(body) || typeof body.changed !== 'boolean' || !isRecord(body.details)) {
    throw new ApiError('invalid_response');
  }
  return { ...(body as unknown as ActivationResult), details: checkedDetails(body.details) };
}

/** Отменить непринятую загрузку: запись и аудит остаются, файл убирается. */
export async function cancelImport(batchId: number): Promise<CancellationResult> {
  const body = await postJson<unknown>(`${ADMIN_IMPORTS_ENDPOINT}/${batchId}/cancel`, undefined);
  if (!isRecord(body) || typeof body.changed !== 'boolean' || !isRecord(body.details)) {
    throw new ApiError('invalid_response');
  }
  return { ...(body as unknown as CancellationResult), details: checkedDetails(body.details) };
}

export function templatePath(datasetType: DatasetType): string {
  return `${ADMIN_IMPORTS_ENDPOINT}/templates/${encodeURIComponent(datasetType)}`;
}

export async function downloadTemplate(datasetType: DatasetType): Promise<DownloadedFile> {
  return getFile(templatePath(datasetType));
}
