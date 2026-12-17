import type { AuthUser, RoleCode } from '../api/types';

export const ROLE_LABELS: Readonly<Record<string, string>> = {
  USER: 'Пользователь',
  ADMIN: 'Администратор',
};

/** Роли, которым backend открывает Dashboard (D63). */
export const DASHBOARD_ROLES: readonly RoleCode[] = ['USER', 'ADMIN'];
export const ADMIN_ROLES: readonly RoleCode[] = ['ADMIN'];

export function hasAnyRole(user: AuthUser, roles: readonly RoleCode[]): boolean {
  return user.roles.some((role) => roles.includes(role));
}

export function roleLabel(role: RoleCode): string {
  return ROLE_LABELS[role] ?? role;
}

/** Имя для шапки: полное имя, если оно есть, иначе email. */
export function displayName(user: AuthUser): string {
  return user.full_name?.trim() ? user.full_name : user.email;
}
