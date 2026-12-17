/**
 * Authentication API v1 (этап 8). Источник истины — backend: frontend не проверяет коды, не
 * хранит токен и не решает, существует ли пользователь.
 */

import { ApiError, getJson, postEmpty, postJson } from './client';
import type { AuthSession, AuthUser } from './types';

export const AUTH_ENDPOINTS = {
  requestCode: '/api/v1/auth/request-code',
  verifyCode: '/api/v1/auth/verify-code',
  me: '/api/v1/auth/me',
  logout: '/api/v1/auth/logout',
} as const;

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

/**
 * Берёт из ответа только известные поля. Если backend когда-нибудь добавит в ответ что-то
 * лишнее, оно не попадёт в состояние приложения.
 */
export function toAuthSession(body: unknown): AuthSession {
  if (!isObject(body) || !isObject(body.user) || typeof body.expires_at !== 'string') {
    throw new ApiError('invalid_response');
  }
  const { email, full_name: fullName, roles } = body.user;
  if (
    typeof email !== 'string' ||
    !(fullName === null || typeof fullName === 'string') ||
    !Array.isArray(roles) ||
    !roles.every((role) => typeof role === 'string')
  ) {
    throw new ApiError('invalid_response');
  }
  const user: AuthUser = { email, full_name: fullName, roles: [...roles] };
  return { user, expires_at: body.expires_at };
}

/** Запрос кода. Ответ одинаков для любого адреса: успех не означает, что пользователь есть. */
export async function requestCode(email: string): Promise<void> {
  const body = await postJson<unknown>(AUTH_ENDPOINTS.requestCode, { email });
  if (!isObject(body) || body.status !== 'accepted') {
    throw new ApiError('invalid_response');
  }
}

/** Проверка кода. Cookie сессии ставит backend; в ответе — только пользователь и срок. */
export async function verifyCode(email: string, code: string): Promise<AuthSession> {
  return toAuthSession(await postJson<unknown>(AUTH_ENDPOINTS.verifyCode, { email, code }));
}

/** Текущая сессия по cookie: 401 `AUTH_REQUIRED`, если её нет. */
export async function getMe(signal?: AbortSignal): Promise<AuthSession> {
  return toAuthSession(await getJson<unknown>(AUTH_ENDPOINTS.me, {}, signal));
}

/** Выход: сессия отзывается на сервере, cookie удаляет backend. */
export async function logout(): Promise<void> {
  await postEmpty(AUTH_ENDPOINTS.logout);
}
