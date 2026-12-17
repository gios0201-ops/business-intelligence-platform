import { Alert, App, Button, Card, Flex, Grid, Input, Select, Table, Tag, Tooltip, Typography } from 'antd';
import type { TableColumnsType } from 'antd';
import { useMemo, useRef, useState } from 'react';

import {
  ADMIN_USERS_PAGE_SIZE,
  createUser as createUserRequest,
  updateUser as updateUserRequest,
} from '../../api/adminUsers';
import { ApiError } from '../../api/client';
import type { AdminUser, CreateUserBody, UpdateUserBody } from '../../api/types';
import { useAuth, useAuthenticatedSession } from '../../auth/AuthProvider';
import { roleLabel } from '../../auth/roles';
import { accessOutcome, useAccessError } from '../../auth/useAccessError';
import { useAdminUsers } from '../../hooks/useAdminUsers';
import { NoAccessPage } from '../NoAccessPage';
import { ADMIN_MESSAGES, adminErrorMessage } from './messages';
import { DeleteUserDialog } from './DeleteUserDialog';
import { UserFormModal, type SaveResult } from './UserFormModal';

type StatusFilter = 'all' | 'active' | 'inactive';

/** Пустой список объясняет, что именно пусто: поиск, рабочий список или список отключённых. */
function emptyText(search: string, status: StatusFilter): string {
  if (search) {
    return 'Пользователи не найдены';
  }
  if (status === 'active') {
    return 'Активных пользователей нет';
  }
  if (status === 'inactive') {
    return 'Отключённых пользователей нет';
  }
  return 'Пользователей нет';
}

const DATE_FORMAT = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' });

function asApiError(reason: unknown): ApiError {
  return reason instanceof ApiError ? reason : new ApiError('network');
}

/**
 * Пользователи: список, заведение, изменение имени и ролей, отключение и включение. Изменения
 * не применяются оптимистично — после успешного ответа список запрашивается заново.
 */
export function AdminUsersPage() {
  const { message, modal } = App.useApp();
  const screens = Grid.useBreakpoint();
  // На узком экране — одна колонка карточкой: действия не уходят за край горизонтальной прокрутки.
  const compact = !screens.md;
  const { user: currentUser } = useAuthenticatedSession();
  const { updateCurrentUser } = useAuth();

  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState('');
  // Рабочий список — активные пользователи: отключённые убраны из повседневного вида и
  // открываются отдельным фильтром (2.5F).
  const [status, setStatus] = useState<StatusFilter>('active');
  const query = useMemo(
    () => ({
      limit: ADMIN_USERS_PAGE_SIZE,
      offset,
      q: search,
      active: status === 'all' ? null : status === 'active',
    }),
    [offset, search, status],
  );
  const { data, loading, error, reload } = useAdminUsers(query);
  const [mutationError, setMutationError] = useState<ApiError | null>(null);
  const listAccess = useAccessError(error);
  const mutationAccess = useAccessError(mutationError);

  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<AdminUser | null>(null);
  const [deleting, setDeleting] = useState<AdminUser | null>(null);
  const [pendingId, setPendingId] = useState<number | null>(null);
  const rowInFlight = useRef(false);

  if (listAccess === 'forbidden' || mutationAccess === 'forbidden') {
    return <NoAccessPage />;
  }

  function afterSave(user: AdminUser) {
    if (user.email === currentUser.email) {
      updateCurrentUser({ email: user.email, full_name: user.full_name, roles: user.roles });
    }
    reload();
  }

  /** Ошибка доступа уходит в общую обработку (вход заново / «Нет доступа»), остальные — вызывающему. */
  function handleFailure(reason: unknown): ApiError {
    const apiError = asApiError(reason);
    if (accessOutcome(apiError)) {
      setMutationError(apiError);
    }
    return apiError;
  }

  async function onCreate(body: CreateUserBody): Promise<SaveResult> {
    try {
      const user = await createUserRequest(body);
      setCreating(false);
      message.success(ADMIN_MESSAGES.created);
      afterSave(user);
      return { ok: true };
    } catch (reason: unknown) {
      return { ok: false, error: handleFailure(reason) };
    }
  }

  async function onUpdate(target: AdminUser, body: UpdateUserBody): Promise<SaveResult> {
    try {
      const user = await updateUserRequest(target.id, body);
      setEditing(null);
      message.success(
        body.is_active === false
          ? ADMIN_MESSAGES.deactivated
          : body.is_active === true
            ? ADMIN_MESSAGES.activated
            : ADMIN_MESSAGES.saved,
      );
      afterSave(user);
      return { ok: true };
    } catch (reason: unknown) {
      return { ok: false, error: handleFailure(reason) };
    }
  }

  async function toggleActive(target: AdminUser) {
    if (rowInFlight.current) {
      return;
    }
    const next = !target.is_active;
    if (!next) {
      const confirmed = await modal.confirm({
        title: 'Отключить пользователя?',
        content:
          `${target.email} потеряет доступ к BI: вход станет невозможен, а все активные сессии ` +
          'будут завершены. Пользователь исчезнет из списка активных, но его загрузки, ' +
          'подтверждения и записи аудита сохранятся — доступ можно вернуть действием «Восстановить».',
        okText: 'Отключить',
        okButtonProps: { danger: true },
        cancelText: 'Отмена',
      });
      if (!confirmed) {
        return;
      }
    }
    rowInFlight.current = true;
    setPendingId(target.id);
    const result = await onUpdate(target, { is_active: next });
    rowInFlight.current = false;
    setPendingId(null);
    if (!result.ok && !accessOutcome(result.error)) {
      message.error(adminErrorMessage(result.error));
    }
  }

  function rolesView(roles: string[]) {
    return roles.length > 0 ? (
      <Flex gap={4} wrap>
        {roles.map((role) => (
          <Tag key={role} color={role === 'ADMIN' ? 'blue' : undefined}>
            {roleLabel(role)}
          </Tag>
        ))}
      </Flex>
    ) : (
      <Tag color="warning">Нет ролей</Tag>
    );
  }

  function statusView(active: boolean) {
    return active ? <Tag color="success">Активен</Tag> : <Tag>Отключён</Tag>;
  }

  function actionsView(user: AdminUser) {
    const self = user.email === currentUser.email;
    const remove = (
      <Button
        size="small"
        danger
        disabled={self}
        aria-label={`Удалить пользователя ${user.email}`}
        onClick={() => setDeleting(user)}
      >
        Удалить
      </Button>
    );
    const toggle = (
      <Button
        size="small"
        danger={user.is_active}
        disabled={self && user.is_active}
        loading={pendingId === user.id}
        onClick={() => void toggleActive(user)}
      >
        {user.is_active ? 'Отключить' : 'Восстановить'}
      </Button>
    );
    return (
      <Flex gap="small" wrap>
        <Button size="small" onClick={() => setEditing(user)}>
          Изменить
        </Button>
        {self && user.is_active ? (
          <Tooltip title={ADMIN_MESSAGES.selfDisable}>
            <span>{toggle}</span>
          </Tooltip>
        ) : (
          toggle
        )}
        {self ? (
          <Tooltip title={ADMIN_MESSAGES.selfDelete}>
            <span>{remove}</span>
          </Tooltip>
        ) : (
          remove
        )}
      </Flex>
    );
  }

  function emailView(value: string) {
    return (
      <Flex gap={4} wrap align="center">
        <Typography.Text style={{ wordBreak: 'break-all' }}>{value}</Typography.Text>
        {value === currentUser.email && <Tag>вы</Tag>}
      </Flex>
    );
  }

  const compactColumns: TableColumnsType<AdminUser> = [
    {
      title: 'Пользователь',
      key: 'user',
      render: (_: unknown, user: AdminUser) => (
        <Flex vertical gap={6}>
          {emailView(user.email)}
          {user.full_name && <Typography.Text type="secondary">{user.full_name}</Typography.Text>}
          <Flex gap={4} wrap>
            {rolesView(user.roles)}
            {statusView(user.is_active)}
          </Flex>
          {actionsView(user)}
        </Flex>
      ),
    },
  ];

  const columns: TableColumnsType<AdminUser> = [
    { title: 'Email', dataIndex: 'email', render: (value: string) => emailView(value) },
    {
      title: 'Имя',
      dataIndex: 'full_name',
      render: (value: string | null) => value ?? <Typography.Text type="secondary">—</Typography.Text>,
    },
    { title: 'Роли', dataIndex: 'roles', render: (roles: string[]) => rolesView(roles) },
    { title: 'Статус', dataIndex: 'is_active', render: (active: boolean) => statusView(active) },
    {
      title: 'Последний вход',
      dataIndex: 'last_login_at',
      responsive: ['lg'],
      render: (value: string | null) =>
        value ? DATE_FORMAT.format(new Date(value)) : <Typography.Text type="secondary">—</Typography.Text>,
    },
    { title: 'Действия', key: 'actions', render: (_: unknown, user: AdminUser) => actionsView(user) },
  ];

  return (
    <Flex vertical gap="middle">
      <Flex wrap gap="small" justify="space-between" align="center">
        <Flex wrap gap="small" align="center">
          <Input.Search
            aria-label="Поиск пользователей"
            placeholder="Поиск по email или имени"
            allowClear
            maxLength={200}
            style={{ width: 280, maxWidth: '100%' }}
            onSearch={(value) => {
              setOffset(0);
              setSearch(value.trim());
            }}
          />
          <Select<StatusFilter>
            aria-label="Статус"
            value={status}
            style={{ width: 160 }}
            onChange={(value) => {
              setOffset(0);
              setStatus(value);
            }}
            options={[
              { value: 'active', label: 'Активные' },
              { value: 'inactive', label: 'Отключённые' },
              { value: 'all', label: 'Все' },
            ]}
          />
        </Flex>
        <Button type="primary" onClick={() => setCreating(true)}>
          Добавить пользователя
        </Button>
      </Flex>

      {error && !listAccess ? (
        <Alert
          type="error"
          showIcon
          title="Не удалось загрузить список пользователей"
          description={adminErrorMessage(error)}
          action={
            <Button size="small" onClick={reload}>
              Повторить
            </Button>
          }
        />
      ) : (
        <Card size="small" styles={{ body: { padding: 0 } }}>
          <Table<AdminUser>
            rowKey="id"
            size="middle"
            columns={compact ? compactColumns : columns}
            dataSource={data?.items ?? []}
            loading={loading}
            scroll={compact ? undefined : { x: 720 }}
            locale={{ emptyText: emptyText(search, status) }}
            pagination={{
              current: Math.floor(offset / ADMIN_USERS_PAGE_SIZE) + 1,
              pageSize: ADMIN_USERS_PAGE_SIZE,
              total: data?.total ?? 0,
              showSizeChanger: false,
              hideOnSinglePage: true,
              onChange: (page) => setOffset((page - 1) * ADMIN_USERS_PAGE_SIZE),
            }}
          />
        </Card>
      )}

      {creating && (
        <UserFormModal mode="create" onCancel={() => setCreating(false)} onCreate={onCreate} />
      )}
      {editing && (
        <UserFormModal
          mode="edit"
          user={editing}
          isCurrentUser={editing.email === currentUser.email}
          onCancel={() => setEditing(null)}
          onUpdate={(body) => onUpdate(editing, body)}
        />
      )}
      <DeleteUserDialog
        open={deleting !== null}
        user={deleting}
        onClose={() => setDeleting(null)}
        onDeleted={() => {
          setDeleting(null);
          message.success(ADMIN_MESSAGES.deleted);
          reload();
        }}
        onAccessError={setMutationError}
      />
    </Flex>
  );
}
