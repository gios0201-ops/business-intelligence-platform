// Modified for the Nova BI demo edition. See NOTICE.
import { afterEach, describe, expect, it, vi } from 'vitest';

import { jsonResponse, stubApi, USER_SESSION } from '../test/auth';
import { AUTH_ENDPOINTS, getMe, logout, requestCode, toAuthSession, verifyCode } from './auth';
import { ApiError } from './client';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Authentication API client', () => {
  it('все запросы — на тот же origin и с cookie только своего origin', async () => {
    const fetchMock = stubApi({
      'POST /api/v1/auth/request-code': () => jsonResponse({ status: 'accepted' }, 202),
      'POST /api/v1/auth/verify-code': () => jsonResponse(USER_SESSION),
      'GET /api/v1/auth/me': () => jsonResponse(USER_SESSION),
      'POST /api/v1/auth/logout': () => new Response(null, { status: 204 }),
    });

    await requestCode('user@nova.test');
    await verifyCode('user@nova.test', '123456');
    await getMe();
    await logout();

    expect(Object.values(AUTH_ENDPOINTS).every((path) => path.startsWith('/api/v1/auth/'))).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(4);
    for (const [url, init] of fetchMock.mock.calls) {
      expect(String(url)).toMatch(/^\/api\/v1\/auth\//);
      expect(init?.credentials).toBe('same-origin');
      const headers = new Headers(init?.headers);
      expect(headers.has('Authorization')).toBe(false);
    }
    expect(JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body))).toEqual({ email: 'user@nova.test' });
    expect(JSON.parse(String(fetchMock.mock.calls[1]?.[1]?.body))).toEqual({
      email: 'user@nova.test',
      code: '123456',
    });
    expect(fetchMock.mock.calls[3]?.[1]?.body).toBeUndefined();
  });

  it('в сессию попадают только пользователь и срок: лишние поля ответа отбрасываются', () => {
    const session = toAuthSession({
      ...USER_SESSION,
      session_token: 'must-not-be-kept',
      user: { ...USER_SESSION.user, user_id: 42, token_hash: 'x' },
    });

    expect(session).toEqual(USER_SESSION);
    expect(JSON.stringify(session)).not.toMatch(/token|user_id|hash|must-not-be-kept/);
  });

  it.each([
    null,
    {},
    { user: USER_SESSION.user },
    { expires_at: USER_SESSION.expires_at },
    { ...USER_SESSION, user: { ...USER_SESSION.user, roles: 'USER' } },
  ])('неожиданный ответ сессии — invalid_response: %j', (body) => {
    expect(() => toAuthSession(body)).toThrow(ApiError);
  });

  it('401 INVALID_OR_EXPIRED_CODE и AUTH_REQUIRED — доменные ошибки с кодом', async () => {
    stubApi({
      'POST /api/v1/auth/verify-code': () =>
        jsonResponse(
          { error: { code: 'INVALID_OR_EXPIRED_CODE', message: 'Invalid or expired verification code' } },
          401,
        ),
      'GET /api/v1/auth/me': () =>
        jsonResponse({ error: { code: 'AUTH_REQUIRED', message: 'Authentication required' } }, 401),
    });

    await expect(verifyCode('user@nova.test', '000000')).rejects.toMatchObject({
      kind: 'domain',
      code: 'INVALID_OR_EXPIRED_CODE',
      status: 401,
    });
    await expect(getMe()).rejects.toMatchObject({ code: 'AUTH_REQUIRED', status: 401 });
  });

  it('request-code: только 202 accepted считается успехом', async () => {
    stubApi({ 'POST /api/v1/auth/request-code': () => jsonResponse({ status: 'other' }, 202) });

    await expect(requestCode('user@nova.test')).rejects.toMatchObject({ kind: 'invalid_response' });
  });

  it('сеть и 5xx при выходе — ошибка, а не молчаливый успех', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(async () => Promise.reject(new TypeError('offline'))));
    await expect(logout()).rejects.toMatchObject({ kind: 'network' });

    stubApi({ 'POST /api/v1/auth/logout': () => new Response('<html>', { status: 502 }) });
    await expect(logout()).rejects.toMatchObject({ kind: 'http', status: 502 });
  });
});
