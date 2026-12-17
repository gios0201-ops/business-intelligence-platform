/**
 * Статические проверки исходников: контракт D49/D54 соблюдается во всём коде frontend.
 */

import { describe, expect, it } from 'vitest';

const sources = import.meta.glob<string>(['./**/*.{ts,tsx}', '!./**/*.test.{ts,tsx}'], {
  query: '?raw',
  import: 'default',
  eager: true,
});

describe('исходники frontend', () => {
  it('проверяются реальные файлы', () => {
    expect(Object.keys(sources)).toContain('./utils/formatters.ts');
    expect(Object.keys(sources).length).toBeGreaterThan(15);
  });

  it('старое поле средней численности нигде не используется', () => {
    const legacyField = ['average', 'actual'].join('_');
    const offenders = Object.entries(sources)
      .filter(([, text]) => new RegExp(`\\b${legacyField}\\b`).test(text))
      .map(([path]) => path);

    expect(offenders).toEqual([]);
  });

  it('десятичные строки не превращаются в number вне адаптера графиков', () => {
    const offenders = Object.entries(sources)
      .filter(([path]) => path !== './utils/chartNumbers.ts')
      .filter(([, text]) => /\bparseFloat\b|\bNumber\(/.test(text))
      .map(([path]) => path);

    expect(offenders).toEqual([]);
    expect(sources['./utils/chartNumbers.ts']).toContain(
      'Presentation-only conversion, not for business calculations.',
    );
  });

  it('API вызывается только через клиент и только по относительному адресу', () => {
    const fetchCallers = Object.entries(sources)
      .filter(([, text]) => /\bfetch\(/.test(text))
      .map(([path]) => path);
    const hardcodedHosts = Object.entries(sources)
      .filter(([, text]) => /localhost|127\.0\.0\.1|backend:8000|:8000\b|192\.168\./.test(text))
      .map(([path]) => path);

    expect(fetchCallers).toEqual(['./api/client.ts']);
    expect(hardcodedHosts).toEqual([]);
  });
});
