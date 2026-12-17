import { useCallback, useEffect, useRef, useState } from 'react';

import { ApiError, isAbortError } from '../api/client';

/**
 * Загрузка ресурса API по ключу. Как `useAdminUsers`: запрос стартует в следующей макрозадаче и
 * отменяется при смене ключа, поэтому в StrictMode уходит один запрос, а устаревший ответ не
 * перезаписывает новый. `key = null` — ресурс не запрашивается.
 */
export function useApiResource<T>(key: string | null, load: (signal: AbortSignal) => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(key !== null);
  const [error, setError] = useState<ApiError | null>(null);
  const [attempt, setAttempt] = useState(0);
  const loader = useRef(load);

  useEffect(() => {
    loader.current = load;
  });

  useEffect(() => {
    if (key === null) {
      setLoading(false);
      return undefined;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    const start = setTimeout(() => {
      loader
        .current(controller.signal)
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
  }, [key, attempt]);

  const reload = useCallback(() => setAttempt((value) => value + 1), []);
  return { data, loading, error, reload, setData };
}
