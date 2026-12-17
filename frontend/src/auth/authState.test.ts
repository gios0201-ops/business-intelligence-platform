// Modified for the Nova BI demo edition. See NOTICE.
import { describe, expect, it } from 'vitest';

import { ApiError } from '../api/client';
import { USER_SESSION } from '../test/auth';
import { authReducer, initialAuthState, type AuthState } from './authState';

const authenticated: AuthState = { status: 'authenticated', session: USER_SESSION };
const unauthenticated: AuthState = { status: 'unauthenticated', reason: 'no_session' };

describe('authReducer', () => {
  it('старт — проверка сессии', () => {
    expect(initialAuthState).toEqual({ status: 'bootstrapping' });
  });

  it('bootstrap: 200 → authenticated, 401 → unauthenticated, сеть → unavailable → повтор', () => {
    expect(authReducer(initialAuthState, { type: 'bootstrap_succeeded', session: USER_SESSION })).toEqual(
      authenticated,
    );
    expect(authReducer(initialAuthState, { type: 'bootstrap_unauthenticated' })).toEqual(unauthenticated);
    const error = new ApiError('network');
    const unavailable = authReducer(initialAuthState, { type: 'bootstrap_failed', error });
    expect(unavailable).toEqual({ status: 'unavailable', error });
    expect(authReducer(unavailable, { type: 'bootstrap_retry' })).toEqual({ status: 'bootstrapping' });
  });

  it('вход, завершение сессии и выход', () => {
    expect(authReducer(unauthenticated, { type: 'signed_in', session: USER_SESSION })).toEqual(authenticated);
    expect(authReducer(authenticated, { type: 'session_ended' })).toEqual({
      status: 'unauthenticated',
      reason: 'session_ended',
    });
    expect(authReducer(authenticated, { type: 'logged_out' })).toEqual({
      status: 'unauthenticated',
      reason: 'logged_out',
    });
  });

  it('недопустимые переходы игнорируются', () => {
    // Поздний ответ /me не перезаписывает вход, выполненный после него.
    expect(authReducer(authenticated, { type: 'bootstrap_unauthenticated' })).toBe(authenticated);
    expect(authReducer(unauthenticated, { type: 'session_ended' })).toBe(unauthenticated);
    expect(authReducer(initialAuthState, { type: 'signed_in', session: USER_SESSION })).toBe(
      initialAuthState,
    );
    expect(authReducer(authenticated, { type: 'bootstrap_retry' })).toBe(authenticated);
  });

  it('изменение собственной записи обновляет пользователя только своей сессии', () => {
    const renamed = { ...USER_SESSION.user, full_name: 'Новое Имя', roles: ['USER', 'ADMIN'] };
    expect(authReducer(authenticated, { type: 'current_user_updated', user: renamed })).toEqual({
      status: 'authenticated',
      session: { ...USER_SESSION, user: renamed },
    });
    const stranger = { ...renamed, email: 'other@nova.test' };
    expect(authReducer(authenticated, { type: 'current_user_updated', user: stranger })).toBe(authenticated);
    expect(authReducer(unauthenticated, { type: 'current_user_updated', user: renamed })).toBe(unauthenticated);
  });

  it('в состоянии нет токена и кода — только пользователь и срок', () => {
    expect(Object.keys((authenticated as { session: object }).session).sort()).toEqual(['expires_at', 'user']);
  });
});
