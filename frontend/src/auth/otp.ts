/** Длина одноразового кода по контракту backend (D61). */
export const OTP_LENGTH = 6;

/** Оставляет только цифры и не больше шести: буквы и прочие символы в поле не попадают. */
export function sanitizeOtpInput(value: string): string {
  return value.replace(/\D/g, '').slice(0, OTP_LENGTH);
}

export function isCompleteOtp(value: string): boolean {
  return /^\d{6}$/.test(value);
}
