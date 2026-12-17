// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Адрес возврата после входа (D77). Приходит в `?next=` страницы входа, поэтому считается
 * недоверенным: принимаются только известные внутренние разделы приложения. Внешние адреса
 * (`https://…`, `//host`, `javascript:…`) и неизвестные пути отбрасываются — open redirect
 * невозможен.
 */

export const ROUTES = {
  login: '/login',
  dashboard: '/dashboard',
  reference: '/reference',
  limits: '/limits',
  admin: '/admin',
  adminUsers: '/admin/users',
  adminImports: '/admin/imports',
  adminPlans: '/admin/plans',
  adminPeriods: '/admin/periods',
  adminIncidents: '/admin/diagnostics',
} as const;

const RETURN_PATHS: ReadonlySet<string> = new Set([
  ROUTES.dashboard,
  ROUTES.reference,
  ROUTES.limits,
  ROUTES.admin,
  ROUTES.adminUsers,
  ROUTES.adminImports,
  ROUTES.adminPlans,
  ROUTES.adminPeriods,
  ROUTES.adminIncidents,
]);
/** Карточка загрузки: только числовой идентификатор. */
const IMPORT_DETAILS_PATH = /^\/admin\/imports\/[1-9]\d{0,17}$/;

export function importDetailsPath(batchId: number): string {
  return `${ROUTES.adminImports}/${batchId}`;
}

export function planVersionsPath(year: number | null = null): string {
  return year === null ? ROUTES.adminPlans : `${ROUTES.adminPlans}?year=${year}`;
}
const INTERNAL_BASE = 'http://nova-bi.internal';

function hasControlOrBackslash(value: string): boolean {
  return Array.from(value).some((char) => char === '\\' || char.charCodeAt(0) < 32);
}

export function safeReturnPath(value: string | null | undefined): string | null {
  if (!value || !value.startsWith('/') || value.startsWith('//') || hasControlOrBackslash(value)) {
    return null;
  }
  let url: URL;
  try {
    url = new URL(value, INTERNAL_BASE);
  } catch {
    return null;
  }
  if (
    url.origin !== INTERNAL_BASE ||
    !(RETURN_PATHS.has(url.pathname) || IMPORT_DETAILS_PATH.test(url.pathname))
  ) {
    return null;
  }
  return `${url.pathname}${url.search}`;
}

/** `/login` или `/login?next=…` с проверенным адресом возврата. */
export function loginPath(returnTo: string | null): string {
  const safe = safeReturnPath(returnTo);
  return safe ? `${ROUTES.login}?next=${encodeURIComponent(safe)}` : ROUTES.login;
}
