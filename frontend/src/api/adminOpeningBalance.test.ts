import { afterEach, describe, expect, it, vi } from 'vitest';

import { jsonResponse, stubApi } from '../test/auth';
import { balanceOverview, CONFIRMED_BALANCE, confirmResult, UNCONFIRMED_BALANCE } from '../test/fixtures/openingBalance';
import { ADMIN_OPENING_BALANCE_ENDPOINT, confirmOpeningBalance, getOpeningBalance } from './adminOpeningBalance';
import { CSRF_HEADER } from './client';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Admin API начального остатка', () => {
  it('чтение — GET за год без CSRF; подтверждение — POST с загрузкой, причиной и CSRF', async () => {
    const fetchMock = stubApi({
      [`GET ${ADMIN_OPENING_BALANCE_ENDPOINT}?year=2026`]: () => jsonResponse(balanceOverview(UNCONFIRMED_BALANCE)),
      [`POST ${ADMIN_OPENING_BALANCE_ENDPOINT}/confirm`]: () => jsonResponse(confirmResult(CONFIRMED_BALANCE)),
    });

    const overview = await getOpeningBalance(2026);
    const result = await confirmOpeningBalance(5, 'сверено');

    expect(overview.balance?.can_confirm).toBe(true);
    expect(result.changed).toBe(true);
    const [readCall, confirmCall] = fetchMock.mock.calls;
    expect(new Headers(readCall?.[1]?.headers).has(CSRF_HEADER)).toBe(false);
    expect(new Headers(confirmCall?.[1]?.headers).get(CSRF_HEADER)).toBe('1');
    expect(JSON.parse(String(confirmCall?.[1]?.body))).toEqual({ batch_id: 5, reason: 'сверено' });
  });

  it('год без остатка — `balance = null`; коды ошибок распознаются; неполный ответ — invalid_response', async () => {
    stubApi({
      [`GET ${ADMIN_OPENING_BALANCE_ENDPOINT}?year=2027`]: () => jsonResponse(balanceOverview(null, 2027)),
      [`GET ${ADMIN_OPENING_BALANCE_ENDPOINT}?year=2025`]: () => jsonResponse({ year: 2025, years: [2025], balance: { amount: 1 } }),
      [`POST ${ADMIN_OPENING_BALANCE_ENDPOINT}/confirm`]: () =>
        jsonResponse({ error: { code: 'OPENING_BALANCE_NOT_ACTIVE', message: 'x' } }, 409),
    });

    expect((await getOpeningBalance(2027)).balance).toBeNull();
    await expect(getOpeningBalance(2025)).rejects.toMatchObject({ kind: 'invalid_response' });
    await expect(confirmOpeningBalance(4, 'x')).rejects.toMatchObject({
      code: 'OPENING_BALANCE_NOT_ACTIVE',
      status: 409,
    });
  });
});
