// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Статические проверки хранения сессии: вход работает только через HttpOnly-cookie backend.
 * localStorage как таковой не запрещён — запрещено класть туда учётные данные.
 */

import { describe, expect, it } from 'vitest';

const sources = import.meta.glob<string>(['./**/*.{ts,tsx}', '!./**/*.test.{ts,tsx}', '!./test/**'], {
  query: '?raw',
  import: 'default',
  eager: true,
});

const STORAGE_OF_CREDENTIALS =
  /\b(localStorage|sessionStorage)\s*\.\s*setItem\s*\(\s*['"`][^'"`]*(token|session|auth|otp|code|credential|user)/i;
const COOKIE_ACCESS = /\bdocument\s*\.\s*cookie\b/;
const BEARER = /\bBearer\b|['"]Authorization['"]/;
const INDEXED_DB = /\bindexedDB\b/;

function offenders(pattern: RegExp): string[] {
  return Object.entries(sources)
    .filter(([, text]) => pattern.test(text))
    .map(([path]) => path);
}

describe('хранение сессии во frontend', () => {
  it('проверяются реальные файлы входа', () => {
    expect(Object.keys(sources)).toEqual(
      expect.arrayContaining(['./auth/AuthProvider.tsx', './pages/LoginPage.tsx', './api/auth.ts']),
    );
  });

  it('шаблоны действительно ловят нарушения', () => {
    expect(STORAGE_OF_CREDENTIALS.test(`localStorage.setItem("token", value)`)).toBe(true);
    expect(STORAGE_OF_CREDENTIALS.test(`sessionStorage.setItem('bi_session', value)`)).toBe(true);
    expect(COOKIE_ACCESS.test('document.cookie = "nova_bi_session=x"')).toBe(true);
    expect(BEARER.test('headers.Authorization = `Bearer ${token}`')).toBe(true);
    expect(STORAGE_OF_CREDENTIALS.test(`localStorage.setItem('dashboard-layout', value)`)).toBe(false);
  });

  it('нет токенов и кодов в localStorage / sessionStorage и нет IndexedDB', () => {
    expect(offenders(STORAGE_OF_CREDENTIALS)).toEqual([]);
    expect(offenders(INDEXED_DB)).toEqual([]);
  });

  it('нет работы с document.cookie и Bearer-авторизации', () => {
    expect(offenders(COOKIE_ACCESS)).toEqual([]);
    expect(offenders(BEARER)).toEqual([]);
  });

  it('fetch — только в клиенте, и клиент явно отправляет cookie только своему origin', () => {
    const client = sources['./api/client.ts'] ?? '';
    expect(offenders(/\bfetch\(/)).toEqual(['./api/client.ts']);
    expect(client.match(/\bfetch\(/g)).toHaveLength(1);
    expect(client).toContain("credentials: 'same-origin'");
    expect(offenders(/credentials:\s*['"]include['"]/)).toEqual([]);
  });

  it('заголовок CSRF ставит только общий клиент и только для изменяющих методов', () => {
    const client = sources['./api/client.ts'] ?? '';
    expect(client).toContain("const UNSAFE_METHODS: ReadonlySet<string> = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])");
    expect(client).toContain("headers[CSRF_HEADER] = '1'");
    expect(offenders(/X-CSRF-Protection/i)).toEqual(['./api/client.ts']);
    // Origin формирует браузер: frontend его не подставляет.
    expect(offenders(/['"]Origin['"]\s*[:\]]/)).toEqual([]);
  });

  it('домены сравниваются точно, без endsWith; список — в модуле входа', () => {
    const policy = sources['./auth/emailPolicy.ts'] ?? '';
    expect(policy).toContain('UX validation only; backend policy remains authoritative.');
    expect(policy).not.toMatch(/endsWith|\.includes\(['"`]@/);
    expect(offenders(/ALLOWED_EMAIL_DOMAINS\s*(:|=)/)).toEqual(['./auth/emailPolicy.ts']);
    expect(offenders(/['"`]nova\.test['"`]/)).toEqual(['./auth/emailPolicy.ts']);
  });

  it('нет отладочных способов получить код', () => {
    expect(offenders(/\/dev\/otp|show-code|debug[_-]?code|otp_code/i)).toEqual([]);
    expect(offenders(/docker|console provider|backend log/i)).toEqual([]);
  });
});
