import type { ApiErrorCode, ApiErrorIssue } from './types';

export type ApiErrorKind = 'domain' | 'validation' | 'http' | 'network' | 'invalid_response';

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

export interface DownloadedFile {blob: Blob;fileName: string | null}
function report(path:string, p:QueryParams) {
  if(path==='/api/v1/periods') return 'periods';
  const y=Number(p.year);
  if(![2024,2025,2026].includes(y))throw new ApiError('validation');
  const month=Number(p.as_of?String(p.as_of).slice(-2):p.month);
  const quarter=Number(p.quarter);
  const suffix=String(y)+(month?'-m'+month:quarter?'-q'+quarter:'');
  if(path.startsWith('/api/v1/limits/'))return 'breakdown-'+suffix;
  const section:{[path:string]:string}={'/api/v1/limits':'limits','/api/v1/reference':'reference','/api/v1/dashboard':'dashboard','/api/v1/finance/details':'details'};
  if(!section[path]) throw new ApiError('validation');
  return section[path]+'-'+suffix;
}
async function request(name:string, signal?:AbortSignal) {
  const response=await fetch('/reports/'+name,{signal,credentials:'same-origin'});
  if(!response.ok)throw new ApiError('http',{status:response.status});
  return response;
}
export async function getJson<T>(path:string,p:QueryParams,signal?:AbortSignal):Promise<T>{
  const key=report(path,p);
  const raw=await (await request(key+'.json',signal)).json();
  if(key.startsWith('breakdown-')){
    const name=path.slice('/api/v1/limits/'.length);
    if(!Object.hasOwn(raw,name))throw new ApiError('invalid_response');
    return raw[name];
  }
  if(key.startsWith('details-')){
    const rows=raw.rows.filter((r:{group_code:string;category_code:string})=>
      (!p.group||p.group===r.group_code)&&(!p.category||p.category===r.category_code));
    const offset=Number(p.offset??0),limit=Number(p.limit??50);
    return {...raw,filters:{group:p.group??null,category:p.category??null},limit,offset,total_rows:rows.length,rows:rows.slice(offset,offset+limit)};
  }
  return raw;
}
export async function getFile(path:string,p:QueryParams,signal?:AbortSignal):Promise<DownloadedFile>{
  const name=report(path.replace(/\/export$/,''),p)+'.xlsx';
  const blob=await (await request(name,signal)).blob();
  return {blob,fileName:'Nova-BI-'+name};
}
