import type { ApiError } from '../api/client';
import type { AuthSession, AuthUser } from '../api/types';

/**
 * Состояние аутентификации frontend — одно значение вместо набора флагов.
 *
 * ```
 * bootstrapping ──/me 200──▶ authenticated ──logout / 401 AUTH_REQUIRED──▶ unauthenticated
 *       │  └──/me 401──▶ unauthenticated ──verify-code 200──▶ authenticated
 *       └──сеть / 5xx──▶ unavailable ──повтор──▶ bootstrapping
 * ```
 *
 * «Нет доступа» (403, нет нужной роли) — не состояние сессии: пользователь аутентифицирован,
 * а доступ зависит от раздела. Это решает маршрутизация по ролям и ответ API раздела.
 */
export type AuthState =
  | { status: 'bootstrapping' }
  | { status: 'unavailable'; error: ApiError }
  | { status: 'unauthenticated'; reason: 'no_session' | 'session_ended' | 'logged_out' }
  | { status: 'authenticated'; session: AuthSession };

export type AuthAction =
  | { type: 'bootstrap_succeeded'; session: AuthSession }
  | { type: 'bootstrap_unauthenticated' }
  | { type: 'bootstrap_failed'; error: ApiError }
  | { type: 'bootstrap_retry' }
  | { type: 'signed_in'; session: AuthSession }
  | { type: 'session_ended' }
  | { type: 'logged_out' }
  | { type: 'current_user_updated'; user: AuthUser };

export const initialAuthState: AuthState = { status: 'bootstrapping' };

export function authReducer(state: AuthState, action: AuthAction): AuthState {
  switch (action.type) {
    case 'bootstrap_succeeded':
      return state.status === 'bootstrapping'
        ? { status: 'authenticated', session: action.session }
        : state;
    case 'bootstrap_unauthenticated':
      return state.status === 'bootstrapping'
        ? { status: 'unauthenticated', reason: 'no_session' }
        : state;
    case 'bootstrap_failed':
      return state.status === 'bootstrapping' ? { status: 'unavailable', error: action.error } : state;
    case 'bootstrap_retry':
      return state.status === 'unavailable' ? { status: 'bootstrapping' } : state;
    case 'signed_in':
      return state.status === 'unauthenticated'
        ? { status: 'authenticated', session: action.session }
        : state;
    case 'session_ended':
      return state.status === 'authenticated'
        ? { status: 'unauthenticated', reason: 'session_ended' }
        : state;
    case 'logged_out':
      return state.status === 'authenticated'
        ? { status: 'unauthenticated', reason: 'logged_out' }
        : state;
    case 'current_user_updated':
      // Администратор изменил собственную запись (имя, роли): email неизменяем и служит ключом.
      return state.status === 'authenticated' && state.session.user.email === action.user.email
        ? { status: 'authenticated', session: { ...state.session, user: action.user } }
        : state;
  }
}
