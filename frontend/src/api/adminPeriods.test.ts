import { afterEach, describe, expect, it, vi } from 'vitest';

import { jsonResponse, stubApi } from '../test/auth';
import { PERIODS_2026 } from '../test/fixtures/periods';
import { ADMIN_PERIODS_ENDPOINT, changePeriodStatus, getAdminPeriods } from './adminPeriods';
import { CSRF_HEADER } from './client';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Admin API периодов', () => {
  it('список — GET без CSRF (год только если выбран), действие — POST с причиной и CSRF', async () => {
    const fetchMock = stubApi({
      [`GET ${ADMIN_PERIODS_ENDPOINT}`]: () => jsonResponse(PERIODS_2026),
      [`GET ${ADMIN_PERIODS_ENDPOINT}?year=2026`]: () => jsonResponse(PERIODS_2026),
      [`POST ${ADMIN_PERIODS_ENDPOINT}/FIN_FACT/2026-09/close`]: () =>
        jsonResponse({
          dataset_type: 'FIN_FACT',
          period: '2026-09',
          from_status: 'OPEN',
          to_status: 'CLOSED',
          changed: true,
        }),
    });

    const list = await getAdminPeriods(null);
    await getAdminPeriods(2026);
    const change = await changePeriodStatus('close', 'FIN_FACT', '2026-09', 'сверено');

    expect(list.items).toHaveLength(12);
    expect(change.changed).toBe(true);
    const [listCall, , closeCall] = fetchMock.mock.calls;
    expect(new Headers(listCall?.[1]?.headers).has(CSRF_HEADER)).toBe(false);
    expect(new Headers(closeCall?.[1]?.headers).get(CSRF_HEADER)).toBe('1');
    expect(JSON.parse(String(closeCall?.[1]?.body))).toEqual({ reason: 'сверено' });
  });

  it('коды ошибок периодов распознаются; неполный ответ — invalid_response', async () => {
    stubApi({
      [`POST ${ADMIN_PERIODS_ENDPOINT}/FIN_FACT/2026-11/close`]: () =>
        jsonResponse({ error: { code: 'PERIOD_STATUS_CONFLICT', message: 'x' } }, 409),
      [`POST ${ADMIN_PERIODS_ENDPOINT}/FIN_FACT/2028-01/reopen`]: () =>
        jsonResponse({ error: { code: 'PERIOD_NOT_FOUND', message: 'x' } }, 404),
      [`GET ${ADMIN_PERIODS_ENDPOINT}`]: () => jsonResponse({ year: 2026, years: [2026], items: [{ period: '2026-01' }] }),
    });

    await expect(changePeriodStatus('close', 'FIN_FACT', '2026-11', 'x')).rejects.toMatchObject({
      code: 'PERIOD_STATUS_CONFLICT',
      status: 409,
    });
    await expect(changePeriodStatus('reopen', 'FIN_FACT', '2028-01', 'x')).rejects.toMatchObject({
      code: 'PERIOD_NOT_FOUND',
      status: 404,
    });
    await expect(getAdminPeriods(null)).rejects.toMatchObject({ kind: 'invalid_response' });
  });
});
