import { useCallback, useRef, useState } from 'react';

import { ApiError } from '../api/client';
import { useAuth } from './AuthProvider';
import { authErrorMessage } from './messages';

/**
 * Выход с защитой от двойного запроса. Если `POST /logout` не прошёл (сеть, 5xx), приложение
 * не делает вид, что сессия удалена: пользователь остаётся в системе и видит ошибку.
 */
export function useLogout() {
  const { logout } = useAuth();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inFlight = useRef(false);

  const run = useCallback(async () => {
    if (inFlight.current) {
      return;
    }
    inFlight.current = true;
    setLoading(true);
    setError(null);
    try {
      await logout();
    } catch (reason: unknown) {
      setError(
        `Выход не выполнен: ${authErrorMessage(reason instanceof ApiError ? reason : new ApiError('network')).toLowerCase()}.`,
      );
      setLoading(false);
    } finally {
      inFlight.current = false;
    }
  }, [logout]);

  return { logout: run, loading, error };
}
