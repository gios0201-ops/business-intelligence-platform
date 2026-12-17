import { useEffect } from 'react';

import type { ApiError } from '../api/client';
import { useAuth } from './AuthProvider';

export type AccessOutcome = 'session_ended' | 'forbidden' | null;

/** 401 — сессии больше нет; 403 (кроме отказа CSRF) — нет прав на раздел. */
export function accessOutcome(error: ApiError | null): AccessOutcome {
  if (error?.status === 401) {
    return 'session_ended';
  }
  if (error?.status === 403 && error.code !== 'CSRF_FAILED') {
    return 'forbidden';
  }
  return null;
}

/**
 * Отказ API в доступе у вошедшего пользователя (D68): 401 завершает сессию во frontend (вход
 * заново, без обновления токена), 403 — «Нет доступа» вместо ошибки загрузки.
 */
export function useAccessError(error: ApiError | null): AccessOutcome {
  const { endSession } = useAuth();
  const outcome = accessOutcome(error);

  useEffect(() => {
    if (outcome === 'session_ended') {
      endSession();
    }
  }, [endSession, outcome]);

  return outcome;
}
