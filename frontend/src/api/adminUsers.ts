/** Admin API управления пользователями (D73). Только для ADMIN; права проверяет backend. */

import { ApiError, deleteJson, getJson, patchJson, postJson } from './client';
import type {
  AdminUser,
  AdminUserList,
  CreateUserBody,
  DeletedUser,
  UpdateUserBody,
} from './types';

export const ADMIN_USERS_ENDPOINT = '/api/v1/admin/users';
export const ADMIN_USERS_PAGE_SIZE = 50;

export interface UserListQuery {
  limit: number;
  offset: number;
  q?: string;
  active?: boolean | null;
}

function isAdminUser(body: unknown): body is AdminUser {
  return (
    typeof body === 'object' &&
    body !== null &&
    'id' in body &&
    'email' in body &&
    'is_active' in body &&
    Array.isArray((body as { roles?: unknown }).roles)
  );
}

function checkedUser(body: unknown): AdminUser {
  if (!isAdminUser(body)) {
    throw new ApiError('invalid_response');
  }
  return body;
}

export async function listUsers(query: UserListQuery, signal?: AbortSignal): Promise<AdminUserList> {
  const body = await getJson<unknown>(
    ADMIN_USERS_ENDPOINT,
    {
      limit: query.limit,
      offset: query.offset,
      q: query.q?.trim() ? query.q.trim() : null,
      active: query.active === null || query.active === undefined ? null : String(query.active),
    },
    signal,
  );
  if (
    typeof body !== 'object' ||
    body === null ||
    !Array.isArray((body as AdminUserList).items) ||
    typeof (body as AdminUserList).total !== 'number'
  ) {
    throw new ApiError('invalid_response');
  }
  const list = body as AdminUserList;
  return { ...list, items: list.items.map(checkedUser) };
}

export async function createUser(body: CreateUserBody): Promise<AdminUser> {
  return checkedUser(await postJson<unknown>(ADMIN_USERS_ENDPOINT, body));
}

export async function updateUser(id: number, body: UpdateUserBody): Promise<AdminUser> {
  return checkedUser(await patchJson<unknown>(`${ADMIN_USERS_ENDPOINT}/${id}`, body));
}

/**
 * Полностью удаляет пользователя (2.5G). `confirmation` — его же email: подтверждение
 * проверяет backend, а не только интерфейс.
 */
export async function deleteUser(id: number, confirmation: string): Promise<DeletedUser> {
  const body = await deleteJson<unknown>(`${ADMIN_USERS_ENDPOINT}/${id}`, { confirmation });
  if (
    typeof body !== 'object' ||
    body === null ||
    typeof (body as Record<string, unknown>).user_id !== 'number'
  ) {
    throw new ApiError('invalid_response');
  }
  return body as DeletedUser;
}
