import { describe, expect, it } from 'vitest';

import { ApiError } from '../api/client';
import { AUTH_MESSAGES, authErrorMessage } from './messages';

describe('authErrorMessage', () => {
  it('сеть недоступна → отдельный текст', () => {
    expect(authErrorMessage(new ApiError('network'))).toBe(AUTH_MESSAGES.network);
  });

  it('неверный или истёкший код → текст без причины отказа', () => {
    const error = new ApiError('domain', { code: 'INVALID_OR_EXPIRED_CODE', status: 400 });

    expect(authErrorMessage(error)).toBe(AUTH_MESSAGES.invalidCode);
  });

  it('429 от Nginx → «слишком много запросов» (этап 13B)', () => {
    const withCode = new ApiError('domain', { code: 'RATE_LIMITED', status: 429 });
    const withoutCode = new ApiError('http', { status: 429 });

    expect(authErrorMessage(withCode)).toBe(AUTH_MESSAGES.rateLimited);
    expect(authErrorMessage(withoutCode)).toBe(AUTH_MESSAGES.rateLimited);
    expect(AUTH_MESSAGES.rateLimited).toBe('Слишком много запросов. Попробуйте немного позже.');
  });

  it('текст 429 не зависит от того, существует ли адрес', () => {
    const first = authErrorMessage(new ApiError('domain', { code: 'RATE_LIMITED', status: 429 }));
    const second = authErrorMessage(new ApiError('domain', { code: 'RATE_LIMITED', status: 429 }));

    expect(first).toBe(second);
    expect(first).not.toMatch(/найден|зарегистр|существ/i);
  });

  it('прочие ошибки → нейтральный текст', () => {
    expect(authErrorMessage(new ApiError('http', { status: 500 }))).toBe(AUTH_MESSAGES.unavailable);
  });
});
