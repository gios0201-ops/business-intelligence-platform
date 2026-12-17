import { describe, expect, it } from 'vitest';

import { isCompleteOtp, OTP_LENGTH, sanitizeOtpInput } from './otp';

describe('OTP input', () => {
  it.each([
    ['123456', '123456'],
    ['12a3b4', '1234'],
    ['abcdef', ''],
    ['1234567890', '123456'],
    [' 12 34 56 ', '123456'],
    ['١٢٣', ''],
  ])('%j → %j', (input, expected) => {
    expect(sanitizeOtpInput(input)).toBe(expected);
  });

  it('полный код — ровно шесть цифр', () => {
    expect(OTP_LENGTH).toBe(6);
    expect(isCompleteOtp('123456')).toBe(true);
    expect(isCompleteOtp('000000')).toBe(true);
    expect(isCompleteOtp('12345')).toBe(false);
    expect(isCompleteOtp('1234567')).toBe(false);
    expect(isCompleteOtp('12345a')).toBe(false);
  });
});
