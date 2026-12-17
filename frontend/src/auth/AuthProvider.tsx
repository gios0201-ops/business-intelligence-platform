import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  type ReactNode,
} from 'react';

import * as authApi from '../api/auth';
import { ApiError, isAbortError } from '../api/client';
import type { AuthSession, AuthUser } from '../api/types';
import { authReducer, initialAuthState, type AuthState } from './authState';

/** Вызовы Authentication API. Подменяются в тестах; по умолчанию — настоящий клиент. */
export interface AuthApi {
  requestCode: (email: string) => Promise<void>;
  verifyCode: (email: string, code: string) => Promise<AuthSession>;
  getMe: (signal?: AbortSignal) => Promise<AuthSession>;
  logout: () => Promise<void>;
}

export const defaultAuthApi: AuthApi = {
  requestCode: authApi.requestCode,
  verifyCode: authApi.verifyCode,
  getMe: authApi.getMe,
  logout: authApi.logout,
};

export interface AuthContextValue {
  state: AuthState;
  api: AuthApi;
  /** Успешный `verify-code`: сессию уже установил backend, здесь — только пользователь в памяти. */
  signIn: (session: AuthSession) => void;
  /** API ответил 401 `AUTH_REQUIRED` для аутентифицированного пользователя: сессия истекла или отозвана. */
  endSession: () => void;
  /** Выход. При ошибке состояние не меняется и ошибка пробрасывается вызывающему. */
  logout: () => Promise<void>;
  /** Повтор проверки сессии после сетевой ошибки или 5xx. */
  retryBootstrap: () => void;
  /** Ответ Admin API на изменение собственной записи: обновить имя и роли в шапке без `/me`. */
  updateCurrentUser: (user: AuthUser) => void;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

/**
 * Состояние входа в памяти React. Источник истины — сессия backend: после перезагрузки
 * страницы состояние восстанавливается только запросом `GET /api/v1/auth/me`. Токен, код и
 * флаги входа не пишутся ни в localStorage, ни в sessionStorage, ни в cookie.
 */
export function AuthProvider({ children, api = defaultAuthApi }: { children: ReactNode; api?: AuthApi }) {
  const [state, dispatch] = useReducer(authReducer, initialAuthState);
  const bootstrapping = state.status === 'bootstrapping';

  useEffect(() => {
    if (!bootstrapping) {
      return undefined;
    }
    // Как в useDashboard: запрос уходит в следующей макрозадаче. В StrictMode первый запуск
    // эффекта отменяется до отправки — на сервер уходит один `/me`, а не два.
    const controller = new AbortController();
    const start = setTimeout(() => {
      api
        .getMe(controller.signal)
        .then((session) => {
          if (!controller.signal.aborted) {
            dispatch({ type: 'bootstrap_succeeded', session });
          }
        })
        .catch((reason: unknown) => {
          if (controller.signal.aborted || isAbortError(reason)) {
            return;
          }
          if (reason instanceof ApiError && reason.status === 401) {
            dispatch({ type: 'bootstrap_unauthenticated' });
            return;
          }
          dispatch({
            type: 'bootstrap_failed',
            error: reason instanceof ApiError ? reason : new ApiError('network'),
          });
        });
    }, 0);
    return () => {
      clearTimeout(start);
      controller.abort();
    };
  }, [api, bootstrapping]);

  const signIn = useCallback((session: AuthSession) => dispatch({ type: 'signed_in', session }), []);
  const endSession = useCallback(() => dispatch({ type: 'session_ended' }), []);
  const retryBootstrap = useCallback(() => dispatch({ type: 'bootstrap_retry' }), []);
  const updateCurrentUser = useCallback(
    (user: AuthUser) => dispatch({ type: 'current_user_updated', user }),
    [],
  );
  const logout = useCallback(async () => {
    await api.logout();
    dispatch({ type: 'logged_out' });
  }, [api]);

  const value = useMemo<AuthContextValue>(
    () => ({ state, api, signIn, endSession, logout, retryBootstrap, updateCurrentUser }),
    [state, api, signIn, endSession, logout, retryBootstrap, updateCurrentUser],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return value;
}

/** Пользователь аутентифицированного раздела приложения. */
export function useAuthenticatedSession(): AuthSession {
  const { state } = useAuth();
  if (state.status !== 'authenticated') {
    throw new Error('useAuthenticatedSession requires an authenticated state');
  }
  return state.session;
}
