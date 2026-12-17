// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Помощники тестов входа. Адреса — плейсхолдеры в разрешённых доменах (D18.b-1), не реальные
 * ящики; имена — синтетические.
 */

import { render, type RenderResult } from '@testing-library/react';
import { App as AntApp } from 'antd';
import type { ReactElement } from 'react';
import { BrowserRouter } from 'react-router';
import { vi } from 'vitest';

import { ApiError } from '../api/client';
import type { AuthSession } from '../api/types';
import { AuthContext, type AuthApi, type AuthContextValue } from '../auth/AuthProvider';

export const USER_SESSION: AuthSession = {
  user: { email: 'user@nova.test', full_name: null, roles: ['USER'] },
  expires_at: '2026-09-17T09:00:00Z',
};

export const ADMIN_SESSION: AuthSession = {
  user: { email: 'admin@nova.test', full_name: 'Тестовый Администратор', roles: ['ADMIN'] },
  expires_at: '2026-09-17T09:00:00Z',
};

export const NO_ROLE_SESSION: AuthSession = {
  user: { email: 'guest@nova.test', full_name: null, roles: [] },
  expires_at: '2026-09-17T09:00:00Z',
};

export const authRequired = () => new ApiError('domain', { code: 'AUTH_REQUIRED', status: 401 });
export const invalidCode = () =>
  new ApiError('domain', { code: 'INVALID_OR_EXPIRED_CODE', status: 401 });

/** API входа на `vi.fn`: по умолчанию сессии нет, запрос кода принимается. */
export function fakeAuthApi(overrides: Partial<AuthApi> = {}) {
  return {
    requestCode: vi.fn<AuthApi['requestCode']>(async () => undefined),
    verifyCode: vi.fn<AuthApi['verifyCode']>(async () => USER_SESSION),
    getMe: vi.fn<AuthApi['getMe']>(async () => Promise.reject(authRequired())),
    logout: vi.fn<AuthApi['logout']>(async () => undefined),
    ...overrides,
  };
}

/** Страница аутентифицированной части без bootstrap: состояние задано напрямую. */
export function renderAuthenticated(
  ui: ReactElement,
  { session = USER_SESSION, ...overrides }: { session?: AuthSession } & Partial<AuthContextValue> = {},
): RenderResult & { auth: AuthContextValue } {
  const auth: AuthContextValue = {
    state: { status: 'authenticated', session },
    api: fakeAuthApi(),
    signIn: vi.fn(),
    endSession: vi.fn(),
    logout: vi.fn(async () => undefined),
    retryBootstrap: vi.fn(),
    updateCurrentUser: vi.fn(),
    ...overrides,
  };
  const result = render(
    <BrowserRouter>
      <AntApp>
        <AuthContext.Provider value={auth}>{ui}</AuthContext.Provider>
      </AntApp>
    </BrowserRouter>,
  );
  return { ...result, auth };
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

export type RouteHandler = (
  init: RequestInit | undefined,
  url?: string,
) => Response | Promise<Response>;

/**
 * Подмена `fetch` по «МЕТОД адрес»; неожиданный запрос — ошибка теста.
 *
 * Ключ сверяется целиком, а если такого нет — по адресу без строки запроса: так один обработчик
 * отвечает на запросы с разными параметрами (например выбор периодов активации). Полный адрес
 * передаётся обработчику вторым аргументом.
 */
export function stubApi(routes: Record<string, RouteHandler>) {
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    const handler = routes[`${method} ${url}`] ?? routes[`${method} ${url.split('?')[0]}`];
    if (!handler) {
      throw new Error(`Unexpected request: ${method} ${url}`);
    }
    return handler(init, url);
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

/**
 * Запросы страницы: `METHOD path` в порядке вызова.
 *
 * Оболочка своих запросов не делает: дата актуализации приходит вместе с данными раздела
 * (2.5H), поэтому фильтровать здесь нечего.
 */
export function requestKeys(fetchMock: ReturnType<typeof stubApi>): string[] {
  return fetchMock.mock.calls.map(([input, init]) => `${init?.method ?? 'GET'} ${String(input)}`);
}
