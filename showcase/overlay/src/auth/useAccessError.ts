import type { ApiError } from '../api/client';
export function useAccessError(error: ApiError | null): 'session_ended'|'forbidden'|null {
  return error?.status === 403 ? 'forbidden' : null;
}
export const accessOutcome = useAccessError;
