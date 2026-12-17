// Modified for the Nova BI demo edition. See NOTICE.
import { afterEach, describe, expect, it, vi } from 'vitest';

import { importDetails, importItem } from '../test/fixtures/imports';
import { jsonResponse, stubApi } from '../test/auth';
import {
  ADMIN_IMPORTS_ENDPOINT,
  applyImport,
  downloadImportFile,
  downloadTemplate,
  listImports,
  rollbackImport,
  uploadImport,
} from './adminImports';
import { ApiError, CSRF_HEADER } from './client';

afterEach(() => {
  vi.unstubAllGlobals();
});

function headersOf(init: RequestInit | undefined): Headers {
  return new Headers(init?.headers);
}

describe('Admin API загрузок', () => {
  it('скачивает оригинал GET-запросом и сохраняет UTF-8 имя файла', async () => {
    const fetchMock = stubApi({
      [`GET ${ADMIN_IMPORTS_ENDPOINT}/41/file`]: () => new Response('original-excel-bytes', {
        headers: {
          'Content-Type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
          'Content-Disposition': `attachment; filename="import-41.xlsx"; filename*=UTF-8''${encodeURIComponent('Факт года.xlsx')}`,
        },
      }),
    });
    const file = await downloadImportFile(41);
    expect(file.fileName).toBe('Факт года.xlsx');
    expect(await file.blob.text()).toBe('original-excel-bytes');
    expect(fetchMock.mock.calls[0]?.[1]?.credentials).toBe('same-origin');
    expect(headersOf(fetchMock.mock.calls[0]?.[1]).has(CSRF_HEADER)).toBe(false);
  });

  it.each(['%ZZ', '..%2Fprivate.xlsx', 'bad%0D%0Aname.xlsx'])(
    'не использует повреждённое или опасное filename*: %s', async (encoded) => {
      stubApi({
        [`GET ${ADMIN_IMPORTS_ENDPOINT}/41/file`]: () => new Response('fixture', {
          headers: { 'Content-Disposition': `attachment; filename="import-41.xlsx"; filename*=UTF-8''${encoded}` },
        }),
      });
      expect((await downloadImportFile(41)).fileName).toBe('import-41.xlsx');
    },
  );
  it('загрузка отправляет multipart-форму с CSRF, без JSON-заголовка и только своему origin', async () => {
    const fetchMock = stubApi({
      [`POST ${ADMIN_IMPORTS_ENDPOINT}`]: () => jsonResponse(importDetails(), 201),
    });
    const file = new File(['PK'], 'Синтетика.xlsx');

    const details = await uploadImport({
      datasetType: 'FIN_PLAN',
      file,
      planVersionCode: 'SYNTHETIC_2027_V1',
      planVersionName: 'Синтетический план 2027',
    });

    const init = fetchMock.mock.calls[0]?.[1];
    const form = init?.body as FormData;
    expect(details.batch_id).toBe(41);
    expect(form).toBeInstanceOf(FormData);
    expect(form.get('dataset_type')).toBe('FIN_PLAN');
    expect(form.get('plan_version_code')).toBe('SYNTHETIC_2027_V1');
    expect(form.get('plan_version_name')).toBe('Синтетический план 2027');
    expect((form.get('file') as File).name).toBe('Синтетика.xlsx');
    expect(headersOf(init).get(CSRF_HEADER)).toBe('1');
    expect(headersOf(init).has('Content-Type')).toBe(false);
    expect(init?.credentials).toBe('same-origin');
  });

  it('применение и откат — POST с CSRF; причина отката в теле', async () => {
    const fetchMock = stubApi({
      [`POST ${ADMIN_IMPORTS_ENDPOINT}/41/apply`]: () => jsonResponse(importDetails({ status: 'APPLIED' })),
      [`POST ${ADMIN_IMPORTS_ENDPOINT}/41/rollback`]: () =>
        jsonResponse(importDetails({ status: 'ROLLED_BACK' })),
    });

    await applyImport(41);
    await rollbackImport(41, 'Загружен не тот месяц');

    const [applyCall, rollbackCall] = fetchMock.mock.calls;
    expect(applyCall?.[1]?.body).toBeUndefined();
    expect(JSON.parse(String(rollbackCall?.[1]?.body))).toEqual({ reason: 'Загружен не тот месяц' });
    for (const [, init] of fetchMock.mock.calls) {
      expect(headersOf(init).get(CSRF_HEADER)).toBe('1');
    }
  });

  it('история: фильтры в параметрах, GET без CSRF', async () => {
    const fetchMock = stubApi({
      [`GET ${ADMIN_IMPORTS_ENDPOINT}?limit=20&offset=40&dataset_type=FIN_FACT&status=APPLIED&year=2027`]:
        () => jsonResponse({ items: [importItem()], total: 41, limit: 20, offset: 40 }),
    });

    const list = await listImports({
      limit: 20,
      offset: 40,
      datasetType: 'FIN_FACT',
      status: 'APPLIED',
      year: 2027,
    });

    expect(list.total).toBe(41);
    expect(headersOf(fetchMock.mock.calls[0]?.[1]).has(CSRF_HEADER)).toBe(false);
  });

  it('из ошибки берутся только batch_id и замечания; ответ Nginx 413 без JSON — http', async () => {
    stubApi({
      [`POST ${ADMIN_IMPORTS_ENDPOINT}`]: (init) => {
        const type = (init?.body as FormData).get('dataset_type');
        if (type === 'FIN_FACT') {
          return jsonResponse(
            { error: { code: 'IMPORT_DUPLICATE', message: 'technical', batch_id: 7, extra: 'x' } },
            409,
          );
        }
        if (type === 'FIN_PLAN') {
          return jsonResponse(
            {
              error: {
                code: 'IMPORT_FILE_REJECTED',
                message: 'technical',
                issues: [
                  { code: 'MISSING_META', message: 'нет листа _META', sheet: null, row: null, column: null },
                  { broken: true },
                ],
              },
            },
            400,
          );
        }
        return new Response('<html>413 Request Entity Too Large</html>', { status: 413 });
      },
    });
    const file = new File(['PK'], 'a.xlsx');

    const duplicate = await uploadImport({ datasetType: 'FIN_FACT', file }).catch((error: unknown) => error);
    const rejected = await uploadImport({
      datasetType: 'FIN_PLAN',
      file,
      planVersionCode: 'P',
      planVersionName: 'P',
    }).catch((error: unknown) => error);
    const tooLarge = await uploadImport({ datasetType: 'OTHER', file }).catch((error: unknown) => error);

    expect(duplicate).toMatchObject({ code: 'IMPORT_DUPLICATE', status: 409, batchId: 7, issues: [] });
    expect(rejected).toMatchObject({
      code: 'IMPORT_FILE_REJECTED',
      batchId: null,
      issues: [{ code: 'MISSING_META', message: 'нет листа _META', sheet: null, row: null, column: null }],
    });
    expect(tooLarge).toBeInstanceOf(ApiError);
    expect(tooLarge).toMatchObject({ kind: 'http', status: 413, code: null });
  });

  it('шаблон скачивается через клиент: имя из Content-Disposition, отказ доступа — ApiError', async () => {
    stubApi({
      [`GET ${ADMIN_IMPORTS_ENDPOINT}/templates/FIN_FACT`]: () =>
        new Response('PK', {
          status: 200,
          headers: { 'Content-Disposition': 'attachment; filename="nova_bi_fin_fact_v1.xlsx"' },
        }),
      [`GET ${ADMIN_IMPORTS_ENDPOINT}/templates/FIN_PLAN`]: () =>
        jsonResponse({ error: { code: 'AUTH_REQUIRED', message: 'x' } }, 401),
    });

    const template = await downloadTemplate('FIN_FACT');
    const denied = await downloadTemplate('FIN_PLAN').catch((error: unknown) => error);

    expect(template.fileName).toBe('nova_bi_fin_fact_v1.xlsx');
    expect(await template.blob.text()).toBe('PK');
    expect(denied).toMatchObject({ code: 'AUTH_REQUIRED', status: 401 });
  });

  it('ответ без обязательных полей — invalid_response', async () => {
    stubApi({ [`GET ${ADMIN_IMPORTS_ENDPOINT}?limit=20&offset=0`]: () => jsonResponse({ items: [{}], total: 1 }) });

    await expect(listImports({ limit: 20, offset: 0 })).rejects.toMatchObject({ kind: 'invalid_response' });
  });
});
