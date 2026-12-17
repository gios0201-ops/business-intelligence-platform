// Modified for the Nova BI demo edition. See NOTICE.
import { afterEach, describe, expect, it, vi } from 'vitest';

import { jsonResponse, stubApi } from '../test/auth';
import { ADMIN_USERS_ENDPOINT, createUser, listUsers, updateUser } from './adminUsers';
import { CSRF_HEADER, postEmpty } from './client';
import type { AdminUser } from './types';

const USER: AdminUser = {
  id: 7,
  email: 'user@nova.test',
  full_name: null,
  is_active: true,
  roles: ['USER'],
  created_at: '2026-09-01T09:00:00Z',
  last_login_at: null,
};

afterEach(() => {
  vi.unstubAllGlobals();
});

function headersOf(init: RequestInit | undefined): Headers {
  return new Headers(init?.headers);
}

describe('CSRF-заголовок в общем клиенте', () => {
  it('A. POST и PATCH автоматически отправляют X-CSRF-Protection: 1 с cookie своего origin', async () => {
    const fetchMock = stubApi({
      [`POST ${ADMIN_USERS_ENDPOINT}`]: () => jsonResponse(USER, 201),
      [`PATCH ${ADMIN_USERS_ENDPOINT}/7`]: () => jsonResponse(USER),
      'POST /api/v1/auth/logout': () => new Response(null, { status: 204 }),
    });

    await createUser({ email: 'user@nova.test', full_name: null, roles: ['USER'] });
    await updateUser(7, { full_name: 'Имя' });
    await postEmpty('/api/v1/auth/logout');

    expect(fetchMock).toHaveBeenCalledTimes(3);
    for (const [, init] of fetchMock.mock.calls) {
      expect(headersOf(init).get(CSRF_HEADER)).toBe('1');
      expect(headersOf(init).has('Origin')).toBe(false);
      expect(init?.credentials).toBe('same-origin');
    }
    expect(CSRF_HEADER).toBe('X-CSRF-Protection');
    expect(JSON.parse(String(fetchMock.mock.calls[1]?.[1]?.body))).toEqual({ full_name: 'Имя' });
  });

  it('B. GET не добавляет заголовок CSRF', async () => {
    const fetchMock = stubApi({
      [`GET ${ADMIN_USERS_ENDPOINT}?limit=50&offset=0&q=anna&active=false`]: () =>
        jsonResponse({ items: [USER], total: 1, limit: 50, offset: 0 }),
    });

    const list = await listUsers({ limit: 50, offset: 0, q: ' anna ', active: false });

    expect(list.items).toEqual([USER]);
    expect(headersOf(fetchMock.mock.calls[0]?.[1]).has(CSRF_HEADER)).toBe(false);
  });

  it('коды ошибок Admin API и CSRF распознаются', async () => {
    stubApi({
      [`POST ${ADMIN_USERS_ENDPOINT}`]: () =>
        jsonResponse({ error: { code: 'CSRF_FAILED', message: 'Request origin validation failed' } }, 403),
      [`PATCH ${ADMIN_USERS_ENDPOINT}/7`]: () =>
        jsonResponse(
          { error: { code: 'LAST_ACTIVE_ADMIN_REQUIRED', message: 'At least one active administrator is required' } },
          409,
        ),
    });

    await expect(createUser({ email: 'x@nova.test', full_name: null, roles: [] })).rejects.toMatchObject({
      code: 'CSRF_FAILED',
      status: 403,
    });
    await expect(updateUser(7, { is_active: false })).rejects.toMatchObject({
      code: 'LAST_ACTIVE_ADMIN_REQUIRED',
      status: 409,
    });
  });
});
