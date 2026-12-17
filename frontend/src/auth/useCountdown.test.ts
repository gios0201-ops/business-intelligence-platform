import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { formatCountdown, useCountdown } from './useCountdown';

afterEach(() => {
  vi.useRealTimers();
});

describe('useCountdown', () => {
  it('отсчитывает секунды до нуля и сбрасывается', () => {
    vi.useFakeTimers();
    const { result } = renderHook(() => useCountdown());
    expect(result.current.remaining).toBe(0);

    act(() => result.current.start(60));
    expect(result.current.remaining).toBe(60);

    act(() => vi.advanceTimersByTime(1000));
    expect(result.current.remaining).toBe(59);

    act(() => vi.advanceTimersByTime(59_000));
    expect(result.current.remaining).toBe(0);

    act(() => result.current.start(60));
    act(() => result.current.reset());
    expect(result.current.remaining).toBe(0);
  });

  it('формат мм:сс', () => {
    expect(formatCountdown(60)).toBe('01:00');
    expect(formatCountdown(59)).toBe('00:59');
    expect(formatCountdown(5)).toBe('00:05');
    expect(formatCountdown(0)).toBe('00:00');
  });
});
