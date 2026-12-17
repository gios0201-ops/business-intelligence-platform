import { describe, expect, it } from 'vitest';

import { loginPath, safeReturnPath } from './returnPath';

describe('адрес возврата после входа', () => {
  it.each([
    ['/dashboard', '/dashboard'],
    ['/dashboard?year=2026&month=8', '/dashboard?year=2026&month=8'],
    ['/admin', '/admin'],
    ['/admin/users', '/admin/users'],
    ['/admin/imports', '/admin/imports'],
    ['/admin/imports/41', '/admin/imports/41'],
    ['/admin/plans', '/admin/plans'],
    ['/admin/plans?year=2027', '/admin/plans?year=2027'],
    ['/admin/periods', '/admin/periods'],
    ['/admin/periods?year=2026', '/admin/periods?year=2026'],
  ])('%s — внутренний раздел', (value, expected) => {
    expect(safeReturnPath(value)).toBe(expected);
  });

  it.each([
    null,
    '',
    'https://evil.example/admin/users',
    '//evil.example/admin/users',
    '/\\evil.example',
    'javascript:alert(1)',
    'dashboard',
    '/login',
    '/unknown',
    '/admin/users/../../login',
    '/admin/imports/0',
    '/admin/imports/abc',
    '/admin/imports/41/apply',
    '/admin/plans/11/activate',
    '/admin/periods/FIN_FACT/2026-09/close',
    '/admin/imports/41/../../../login',
    `/dashboard${String.fromCharCode(10)}Set-Cookie:x`,
    '%2F%2Fevil.example',
  ])('%j отклоняется', (value) => {
    expect(safeReturnPath(value)).toBeNull();
  });

  it('loginPath кодирует только проверенный адрес', () => {
    expect(loginPath('/dashboard?year=2026&month=8')).toBe(
      '/login?next=%2Fdashboard%3Fyear%3D2026%26month%3D8',
    );
    expect(loginPath('https://evil.example')).toBe('/login');
    expect(loginPath(null)).toBe('/login');
  });
});
