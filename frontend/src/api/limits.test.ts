// Modified for the Nova BI demo edition. See NOTICE.
import { afterEach, describe, expect, it, vi } from 'vitest';

import { jsonResponse } from '../test/auth';
import { limitsReport, overheadGroupDetail, withinArticleDetail } from '../test/fixtures/limits';
import { ApiError } from './client';
import {
  LIMITS_ENDPOINT,
  LIMITS_EXPORT_ENDPOINT,
  downloadLimitsExport,
  fetchGgeGroup,
  fetchLimitArticle,
  fetchLimits,
} from './limits';

afterEach(() => {
  vi.unstubAllGlobals();
});

function stubFetch(response: () => Response) {
  const fetchMock = vi.fn<typeof fetch>(async () => response());
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

describe('API лимитов', () => {
  it('сводка года — один GET того же origin с выбранным годом', async () => {
    const fetchMock = stubFetch(() => jsonResponse(limitsReport));

    const report = await fetchLimits(2026);

    expect(LIMITS_ENDPOINT).toBe('/api/v1/limits');
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe('/api/v1/limits?year=2026');
    expect(init?.method).toBe('GET');
    // Деньги и проценты остаются строками backend, `null` — не ноль.
    expect(report.articles[0]?.official_accumulated_rub).toBe('700.00');
    expect(report.articles.find((article) => article.code === 'SYN_NOBUDGET')?.budget_rub).toBeNull();
  });

  it('детализация статьи и группы — по коду в пути и году в запросе', async () => {
    const fetchMock = stubFetch(() => jsonResponse(withinArticleDetail));
    await fetchLimitArticle('SYN WITHIN/1', 2025);
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/v1/limits/articles/SYN%20WITHIN%2F1?year=2025');

    const groupMock = stubFetch(() => jsonResponse(overheadGroupDetail));
    const detail = await fetchGgeGroup('SYN_GGE_OVH', 2026);
    expect(groupMock.mock.calls[0]?.[0]).toBe('/api/v1/limits/gge-groups/SYN_GGE_OVH?year=2026');
    expect(detail.group.official_missing_members).toEqual(['SYN_NOBUDGET']);
  });

  it('ответ не той формы — ошибка ответа, а не пустые лимиты', async () => {
    stubFetch(() => jsonResponse({ articles: [] }));
    await expect(fetchLimits(2026)).rejects.toMatchObject({ kind: 'invalid_response' });

    stubFetch(() => jsonResponse(limitsReport));
    await expect(fetchLimitArticle('SYN_WITHIN', 2026)).rejects.toMatchObject({ kind: 'invalid_response' });
    await expect(fetchGgeGroup('SYN_GGE_OVH', 2026)).rejects.toMatchObject({ kind: 'invalid_response' });
  });

  it('неизвестная статья или группа — доменный код 404', async () => {
    stubFetch(() =>
      jsonResponse({ error: { code: 'LIMIT_ARTICLE_NOT_FOUND', message: 'Limit article not found' } }, 404),
    );
    const article = await fetchLimitArticle('SYN_MISSING', 2026).catch((reason: unknown) => reason);
    expect(article).toBeInstanceOf(ApiError);
    expect(article).toMatchObject({ kind: 'domain', code: 'LIMIT_ARTICLE_NOT_FOUND', status: 404 });

    stubFetch(() => jsonResponse({ error: { code: 'GGE_GROUP_NOT_FOUND', message: 'GGE group not found' } }, 404));
    await expect(fetchGgeGroup('SYN_MISSING', 2026)).rejects.toMatchObject({
      kind: 'domain',
      code: 'GGE_GROUP_NOT_FOUND',
    });
  });

  it('выгрузка XLSX — тем же клиентом, имя файла из заголовка backend', async () => {
    const fetchMock = stubFetch(
      () =>
        new Response('xlsx', {
          status: 200,
          headers: { 'Content-Disposition': 'attachment; filename="nova-bi-limits-2026.xlsx"' },
        }),
    );

    const file = await downloadLimitsExport(2026);

    expect(LIMITS_EXPORT_ENDPOINT).toBe('/api/v1/limits/export');
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/v1/limits/export?year=2026');
    expect(fetchMock.mock.calls[0]?.[1]?.method).toBe('GET');
    expect(file.fileName).toBe('nova-bi-limits-2026.xlsx');
  });
});
