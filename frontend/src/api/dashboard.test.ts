import { afterEach, describe, expect, it, vi } from 'vitest';

import { factDetails, ytdDashboard, yearNotAvailableBody } from '../test/fixtures/dashboard';
import { ApiError } from './client';
import {
  DASHBOARD_ENDPOINT,
  DASHBOARD_EXPORT_ENDPOINT,
  FINANCE_DETAILS_ENDPOINT,
  downloadDashboardExport,
  fetchDashboard,
  fetchFinanceDetails,
} from './dashboard';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('fetchDashboard', () => {
  it('один запрос на единственный endpoint того же origin', async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => jsonResponse(ytdDashboard));
    vi.stubGlobal('fetch', fetchMock);

    await fetchDashboard({ year: 2026, month: 8 });

    expect(DASHBOARD_ENDPOINT).toBe('/api/v1/dashboard');
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe('/api/v1/dashboard?year=2026&month=8');
    expect(url).not.toMatch(/localhost|:8000|backend|^https?:/);
    expect(init?.method).toBe('GET');
  });

  it('режим года — без параметра month', async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => jsonResponse(ytdDashboard));
    vi.stubGlobal('fetch', fetchMock);

    await fetchDashboard({ year: 2026, month: null });

    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/v1/dashboard?year=2026');
  });

  it('деньги из API остаются строками', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => jsonResponse(ytdDashboard)));

    const data = await fetchDashboard({ year: 2026, month: null });

    expect(typeof data.finance_summary.totals.income.fact).toBe('string');
    expect(data.finance_summary.totals.income.fact).toBe('2500.00');
    expect(typeof data.cashflow.closing_balance).toBe('string');
    expect(typeof data.headcount.average_closed_actual[0]?.average).toBe('string');
  });

  it('доменная ошибка → ApiError с кодом, без тела ответа', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => jsonResponse(yearNotAvailableBody, 404)));

    const error = await fetchDashboard({ year: 2030, month: null }).catch((reason: unknown) => reason);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ kind: 'domain', code: 'YEAR_NOT_AVAILABLE', status: 404 });
  });

  it('сетевая ошибка → ApiError network', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => Promise.reject(new TypeError('Failed to fetch'))));

    await expect(fetchDashboard({ year: 2026, month: null })).rejects.toMatchObject({
      kind: 'network',
    });
  });

  it('500 без тела и неожиданный ответ', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => new Response('<html>', { status: 502 })));
    await expect(fetchDashboard({ year: 2026, month: null })).rejects.toMatchObject({
      kind: 'http',
      status: 502,
    });

    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => jsonResponse({ unexpected: true })));
    await expect(fetchDashboard({ year: 2026, month: null })).rejects.toMatchObject({
      kind: 'invalid_response',
    });
  });

  it('отмена запроса пробрасывается как AbortError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(async () => Promise.reject(new DOMException('aborted', 'AbortError'))),
    );

    await expect(fetchDashboard({ year: 2026, month: null })).rejects.toMatchObject({
      name: 'AbortError',
    });
  });
});

const dimensionNotAvailable = {
  error: { code: 'DIMENSION_NOT_AVAILABLE', message: 'Requested filter value is not available' },
};

describe('fetchDashboard: квартал и фильтры', () => {
  it('квартал и фильтры уходят в тот же endpoint одним запросом', async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => jsonResponse(ytdDashboard));
    vi.stubGlobal('fetch', fetchMock);

    await fetchDashboard({ year: 2026, month: null, quarter: 2, group: 'PAYROLL', category: 'SALARY' });

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      '/api/v1/dashboard?year=2026&quarter=2&group=PAYROLL&category=SALARY',
    );
  });

  it('диапазон уходит параметрами period_from и period_to (2.5C)', async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => jsonResponse(ytdDashboard));
    vi.stubGlobal('fetch', fetchMock);

    await fetchDashboard({
      year: 2026,
      month: null,
      periodFrom: '2026-04',
      periodTo: '2026-07',
    });

    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      '/api/v1/dashboard?year=2026&period_from=2026-04&period_to=2026-07',
    );
  });

  it('месяц и квартал вместе не отправляются: квартал задаётся вместо месяца', async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => jsonResponse(ytdDashboard));
    vi.stubGlobal('fetch', fetchMock);

    await fetchDashboard({ year: 2026, month: null, quarter: 3 });

    const url = String(fetchMock.mock.calls[0]?.[0]);
    expect(url).toBe('/api/v1/dashboard?year=2026&quarter=3');
    expect(url).not.toContain('month=');
  });

  it('неизвестный код фильтра → доменная ошибка, а не пустая выдача', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => jsonResponse(dimensionNotAvailable, 404)));

    const error = await fetchDashboard({ year: 2026, month: null, group: 'NO_SUCH' }).catch(
      (reason: unknown) => reason,
    );

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ kind: 'domain', code: 'DIMENSION_NOT_AVAILABLE', status: 404 });
  });
});

describe('fetchFinanceDetails', () => {
  it('относительный адрес со страницей и фильтром', async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => jsonResponse(factDetails));
    vi.stubGlobal('fetch', fetchMock);

    await fetchFinanceDetails({
      year: 2026,
      month: 3,
      group: 'PAYROLL',
      category: 'SALARY',
      limit: 50,
      offset: 50,
    });

    expect(FINANCE_DETAILS_ENDPOINT).toBe('/api/v1/finance/details');
    const url = String(fetchMock.mock.calls[0]?.[0]);
    expect(url).toBe(
      '/api/v1/finance/details?year=2026&month=3&group=PAYROLL&category=SALARY&limit=50&offset=50',
    );
    expect(url).not.toMatch(/localhost|:8000|backend|^https?:/);
  });

  it('суммы строк остаются строками', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => jsonResponse(factDetails)));

    const page = await fetchFinanceDetails({ year: 2026, month: 3, limit: 50, offset: 0 });

    expect(typeof page.rows[0]?.amount).toBe('string');
    expect(page.rows[0]?.amount).toBe('200.00');
    expect(page.total_rows).toBe(factDetails.total_rows);
  });

  it('отказ доступа и неожиданный ответ', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(async () =>
        jsonResponse({ error: { code: 'FORBIDDEN', message: 'no' } }, 403),
      ),
    );
    await expect(fetchFinanceDetails({ year: 2026, month: 3, limit: 50, offset: 0 })).rejects.toMatchObject({
      kind: 'domain',
      code: 'FORBIDDEN',
    });

    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => jsonResponse({ unexpected: true })));
    await expect(fetchFinanceDetails({ year: 2026, month: 3, limit: 50, offset: 0 })).rejects.toMatchObject({
      kind: 'invalid_response',
    });
  });
});

describe('downloadDashboardExport', () => {
  it('файл забирается тем же клиентом, имя — из заголовка ответа', async () => {
    const fetchMock = vi.fn<typeof fetch>(
      async () =>
        new Response('xlsx', {
          status: 200,
          headers: { 'Content-Disposition': 'attachment; filename="dashboard-2026-03.xlsx"' },
        }),
    );
    vi.stubGlobal('fetch', fetchMock);

    const file = await downloadDashboardExport({ year: 2026, month: 3, group: 'PAYROLL' });

    expect(DASHBOARD_EXPORT_ENDPOINT).toBe('/api/v1/dashboard/export');
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/v1/dashboard/export?year=2026&month=3&group=PAYROLL');
    expect(fetchMock.mock.calls[0]?.[1]?.method).toBe('GET');
    expect(file.fileName).toBe('dashboard-2026-03.xlsx');
    expect(await file.blob.text()).toBe('xlsx');
  });

  it('отказ backend остаётся доменной ошибкой, а не пустым файлом', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => jsonResponse(yearNotAvailableBody, 404)));

    await expect(downloadDashboardExport({ year: 2030, month: null })).rejects.toMatchObject({
      kind: 'domain',
      code: 'YEAR_NOT_AVAILABLE',
    });
  });
});

describe('Сравнение периодов: параметры запроса (Phase 1.1)', () => {
  it('выбранная база уходит в Dashboard и в выгрузку, но не в детализацию', async () => {
    const fetchMock = vi.fn<typeof fetch>(async (input) =>
      String(input).startsWith(FINANCE_DETAILS_ENDPOINT)
        ? jsonResponse(factDetails)
        : String(input).startsWith(DASHBOARD_EXPORT_ENDPOINT)
          ? new Response('xlsx', { headers: { 'Content-Disposition': 'attachment; filename="a.xlsx"' } })
          : jsonResponse(ytdDashboard),
    );
    vi.stubGlobal('fetch', fetchMock);
    const period = { year: 2026, month: 8, compareYear: 2026, compareMonth: 3 };

    await fetchDashboard(period);
    await downloadDashboardExport(period);
    await fetchFinanceDetails({ ...period, limit: 50, offset: 0 });

    const urls = fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls[0]).toBe('/api/v1/dashboard?year=2026&month=8&compare_year=2026&compare_month=3');
    expect(urls[1]).toBe(
      '/api/v1/dashboard/export?year=2026&month=8&compare_year=2026&compare_month=3',
    );
    expect(urls[2]).not.toMatch(/compare_/);
  });

  it('без выбранной базы запрос прежний; квартал сравнивается с кварталом', async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => jsonResponse(ytdDashboard));
    vi.stubGlobal('fetch', fetchMock);

    await fetchDashboard({ year: 2026, month: 8 });
    await fetchDashboard({ year: 2026, month: null, quarter: 3, compareYear: 2025, compareQuarter: 3 });

    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/v1/dashboard?year=2026&month=8');
    expect(fetchMock.mock.calls[1]?.[0]).toBe(
      '/api/v1/dashboard?year=2026&quarter=3&compare_year=2025&compare_quarter=3',
    );
  });
});
