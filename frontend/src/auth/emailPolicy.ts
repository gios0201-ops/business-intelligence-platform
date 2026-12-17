// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Разрешённые домены email для входа (D18.b-1, подтверждены бизнесом).
 *
 * UX validation only; backend policy remains authoritative. Проверка здесь лишь избавляет
 * пользователя от лишнего запроса с опечаткой в домене — решение принимает backend
 * (`AUTH_ALLOWED_DOMAINS`).
 */
export const ALLOWED_EMAIL_DOMAINS: readonly string[] = ['demo.test', 'nova.test', 'team.test'];

const MAX_EMAIL_LENGTH = 320;
const MAX_LOCAL_PART_LENGTH = 64;
const LOCAL_PART = /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+$/;
const DOMAIN = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/;

export type EmailCheck =
  | { ok: true; email: string }
  | { ok: false; reason: 'empty' | 'format' | 'domain' };

/** Обрезает пробелы и приводит к нижнему регистру — так же, как backend. */
export function normalizeEmail(raw: string): string {
  return raw.trim().toLowerCase();
}

/**
 * Проверка адреса перед запросом кода. Домен сравнивается целиком: часть после единственного
 * `@` должна в точности совпасть с разрешённым доменом (`nova.test.evil.com` и `evilnova.test`
 * не проходят).
 */
export function checkLoginEmail(raw: string): EmailCheck {
  const email = normalizeEmail(raw);
  if (email === '') {
    return { ok: false, reason: 'empty' };
  }
  const parts = email.split('@');
  if (parts.length !== 2 || email.length > MAX_EMAIL_LENGTH) {
    return { ok: false, reason: 'format' };
  }
  const [local = '', domain = ''] = parts;
  if (
    local.length === 0 ||
    local.length > MAX_LOCAL_PART_LENGTH ||
    !LOCAL_PART.test(local) ||
    /^\.|\.$|\.\./.test(local) ||
    !DOMAIN.test(domain)
  ) {
    return { ok: false, reason: 'format' };
  }
  if (!ALLOWED_EMAIL_DOMAINS.includes(domain)) {
    return { ok: false, reason: 'domain' };
  }
  return { ok: true, email };
}
