// Modified for the Nova BI demo edition. See NOTICE.
import { describe, expect, it } from 'vitest';

import { ALLOWED_EMAIL_DOMAINS, checkLoginEmail, normalizeEmail } from './emailPolicy';

describe('ALLOWED_EMAIL_DOMAINS', () => {
  it('ровно подтверждённый список D18.b-1', () => {
    expect(ALLOWED_EMAIL_DOMAINS).toEqual(['demo.test', 'nova.test', 'team.test']);
  });

  it.each(['user@demo.test', 'user@nova.test', 'user@team.test'])('%s разрешён', (email) => {
    expect(checkLoginEmail(email)).toEqual({ ok: true, email });
  });

  it.each([
    'user@nova.test.evil.com',
    'user@evilnova.test',
    'user@example.com',
    'user@sub.nova.test',
    'user@nova.test@evil.com',
    'user@demo.test.',
    'user@mail-demo.test',
  ])('%s отклонён по домену или формату', (email) => {
    expect(checkLoginEmail(email).ok).toBe(false);
  });

  it('домен сравнивается целиком, а не по окончанию строки', () => {
    expect(checkLoginEmail('user@evilnova.test')).toEqual({ ok: false, reason: 'domain' });
    expect(checkLoginEmail('user@nova.test.evil.com')).toEqual({ ok: false, reason: 'domain' });
  });
});

describe('checkLoginEmail', () => {
  it('обрезает пробелы и приводит к нижнему регистру', () => {
    expect(normalizeEmail('  User.Name@NOVA.TEST ')).toBe('user.name@nova.test');
    expect(checkLoginEmail('  User.Name@NOVA.TEST ')).toEqual({ ok: true, email: 'user.name@nova.test' });
  });

  it.each([
    ['', 'empty'],
    ['   ', 'empty'],
    ['user', 'format'],
    ['user@', 'format'],
    ['@nova.test', 'format'],
    ['us er@nova.test', 'format'],
    ['.user@nova.test', 'format'],
    ['user.@nova.test', 'format'],
    ['us..er@nova.test', 'format'],
    [`${'a'.repeat(65)}@nova.test`, 'format'],
  ])('%j → %s', (email, reason) => {
    expect(checkLoginEmail(email)).toEqual({ ok: false, reason });
  });
});
