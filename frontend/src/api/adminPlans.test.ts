import { afterEach, describe, expect, it, vi } from 'vitest';

import { jsonResponse, stubApi } from '../test/auth';
import { planList, V1_ACTIVE, V2_READY } from '../test/fixtures/plans';
import { activatePlanVersion, ADMIN_PLAN_VERSIONS_ENDPOINT, getPlanVersions } from './adminPlans';
import { CSRF_HEADER } from './client';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Admin API версий плана', () => {
  it('M. список — GET без CSRF, активация — один POST с CSRF из общего клиента', async () => {
    const fetchMock = stubApi({
      [`GET ${ADMIN_PLAN_VERSIONS_ENDPOINT}`]: () => jsonResponse(planList([V1_ACTIVE, V2_READY])),
      [`POST ${ADMIN_PLAN_VERSIONS_ENDPOINT}/12/activate`]: () =>
        jsonResponse({ ...V2_READY, status: 'ACTIVE', is_active: true }),
    });

    const list = await getPlanVersions();
    const activated = await activatePlanVersion(12);

    expect(list.items.map((item) => item.code)).toEqual(['SYNTH_2027_V1', 'SYNTH_2027_V2']);
    expect(activated.is_active).toBe(true);
    const [listCall, activateCall] = fetchMock.mock.calls;
    expect(new Headers(listCall?.[1]?.headers).has(CSRF_HEADER)).toBe(false);
    expect(new Headers(activateCall?.[1]?.headers).get(CSRF_HEADER)).toBe('1');
    expect(activateCall?.[1]?.body).toBeUndefined();
    expect(activateCall?.[1]?.credentials).toBe('same-origin');
  });

  it('коды ошибок версий плана распознаются; неполный ответ — invalid_response', async () => {
    stubApi({
      [`POST ${ADMIN_PLAN_VERSIONS_ENDPOINT}/14/activate`]: () =>
        jsonResponse({ error: { code: 'PLAN_VERSION_NOT_READY', message: 'x' } }, 409),
      [`POST ${ADMIN_PLAN_VERSIONS_ENDPOINT}/99/activate`]: () =>
        jsonResponse({ error: { code: 'PLAN_VERSION_NOT_FOUND', message: 'x' } }, 404),
      [`GET ${ADMIN_PLAN_VERSIONS_ENDPOINT}`]: () => jsonResponse({ years: [2027], items: [{ id: 1 }] }),
    });

    await expect(activatePlanVersion(14)).rejects.toMatchObject({ code: 'PLAN_VERSION_NOT_READY', status: 409 });
    await expect(activatePlanVersion(99)).rejects.toMatchObject({ code: 'PLAN_VERSION_NOT_FOUND', status: 404 });
    await expect(getPlanVersions()).rejects.toMatchObject({ kind: 'invalid_response' });
  });
});
