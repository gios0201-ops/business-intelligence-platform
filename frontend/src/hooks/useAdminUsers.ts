import { useCallback, useEffect, useState } from 'react';

import { listUsers, type UserListQuery } from '../api/adminUsers';
import { ApiError, isAbortError } from '../api/client';
import type { AdminUserList } from '../api/types';

export type UserLister = (query: UserListQuery, signal?: AbortSignal) => Promise<AdminUserList>;

/**
 * Страница списка пользователей. Как `useDashboard`: запрос стартует в следующей макрозадаче и
 * отменяется при смене параметров, поэтому в StrictMode уходит один запрос, а устаревший ответ
 * не перезаписывает новый.
 */
export function useAdminUsers(query: UserListQuery, lister: UserLister = listUsers) {
  const [data, setData] = useState<AdminUserList | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [attempt, setAttempt] = useState(0);
  const { limit, offset, q, active } = query;

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    const start = setTimeout(() => {
      lister({ limit, offset, q, active }, controller.signal)
        .then((response) => {
          if (!controller.signal.aborted) {
            setData(response);
            setLoading(false);
          }
        })
        .catch((reason: unknown) => {
          if (controller.signal.aborted || isAbortError(reason)) {
            return;
          }
          setError(reason instanceof ApiError ? reason : new ApiError('network'));
          setLoading(false);
        });
    }, 0);
    return () => {
      clearTimeout(start);
      controller.abort();
    };
  }, [limit, offset, q, active, attempt, lister]);

  const reload = useCallback(() => setAttempt((value) => value + 1), []);
  return { data, loading, error, reload };
}
