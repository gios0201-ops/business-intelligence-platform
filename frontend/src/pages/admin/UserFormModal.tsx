import { Alert, App, Checkbox, Flex, Form, Input, Modal, Switch, Tooltip, Typography } from 'antd';
import { useRef, useState } from 'react';

import { ApiError } from '../../api/client';
import type { AdminUser, AssignableRole, CreateUserBody, UpdateUserBody } from '../../api/types';
import { checkLoginEmail } from '../../auth/emailPolicy';
import { ROLE_LABELS } from '../../auth/roles';
import { ADMIN_MESSAGES, adminErrorMessage } from './messages';

const ROLE_OPTIONS: readonly AssignableRole[] = ['USER', 'ADMIN'];
const MAX_NAME_LENGTH = 200;
const EMAIL_ERRORS = {
  empty: 'Введите email',
  format: 'Введите корректный email',
  domain: ADMIN_MESSAGES.domain,
} as const;

/** Итог сохранения: ошибка возвращается форме, чтобы показать её рядом с полями. */
export type SaveResult = { ok: true } | { ok: false; error: ApiError };

type Props =
  | {
      mode: 'create';
      onCancel: () => void;
      onCreate: (body: CreateUserBody) => Promise<SaveResult>;
    }
  | {
      mode: 'edit';
      user: AdminUser;
      isCurrentUser: boolean;
      onCancel: () => void;
      onUpdate: (body: UpdateUserBody) => Promise<SaveResult>;
    };

function sameRoles(left: readonly string[], right: readonly string[]): boolean {
  return left.length === right.length && [...left].sort().join() === [...right].sort().join();
}

function assignable(roles: readonly string[]): AssignableRole[] {
  return ROLE_OPTIONS.filter((role) => roles.includes(role));
}

/**
 * Форма заведения и изменения пользователя. Email после заведения не меняется. Для собственной
 * записи нельзя отключить учётную запись и снять роль ADMIN — это подсказка интерфейса, запрет
 * проверяет backend.
 */
export function UserFormModal(props: Props) {
  const { modal } = App.useApp();
  const editing = props.mode === 'edit' ? props.user : null;
  const self = props.mode === 'edit' && props.isCurrentUser;

  const [email, setEmail] = useState('');
  const [emailError, setEmailError] = useState<string | null>(null);
  const [fullName, setFullName] = useState(editing?.full_name ?? '');
  const [roles, setRoles] = useState<AssignableRole[]>(editing ? assignable(editing.roles) : ['USER']);
  const [active, setActive] = useState(editing?.is_active ?? true);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const inFlight = useRef(false);

  const normalizedName = fullName.trim() === '' ? null : fullName.trim();
  const selfAdmin = self && editing !== null && editing.roles.includes('ADMIN');

  function patch(): UpdateUserBody {
    if (!editing) {
      return {};
    }
    const body: UpdateUserBody = {};
    if (normalizedName !== editing.full_name) {
      body.full_name = normalizedName;
    }
    if (!sameRoles(roles, assignable(editing.roles))) {
      body.roles = roles;
    }
    if (active !== editing.is_active) {
      body.is_active = active;
    }
    return body;
  }

  const changes = patch();
  const hasChanges = props.mode === 'create' || Object.keys(changes).length > 0;

  async function run(action: () => Promise<SaveResult>) {
    if (inFlight.current) {
      return;
    }
    inFlight.current = true;
    setSaving(true);
    setFormError(null);
    try {
      const result = await action();
      if (!result.ok) {
        const { error } = result;
        if (error.code === 'USER_ALREADY_EXISTS' || error.code === 'EMAIL_DOMAIN_NOT_ALLOWED') {
          setEmailError(adminErrorMessage(error));
        } else {
          setFormError(adminErrorMessage(error));
        }
      }
    } finally {
      inFlight.current = false;
      setSaving(false);
    }
  }

  async function onSubmit() {
    if (props.mode === 'create') {
      const checked = checkLoginEmail(email);
      if (!checked.ok) {
        setEmailError(EMAIL_ERRORS[checked.reason]);
        return;
      }
      setEmailError(null);
      void run(() => props.onCreate({ email: checked.email, full_name: normalizedName, roles }));
      return;
    }
    if (!hasChanges) {
      return;
    }
    const body = changes;
    const update = props.onUpdate;
    if (body.is_active === false && editing) {
      const confirmed = await modal.confirm({
        title: 'Отключить пользователя?',
        content: `${editing.email} не сможет войти в систему, все его активные сессии будут завершены.`,
        okText: 'Отключить',
        okButtonProps: { danger: true },
        cancelText: 'Отмена',
      });
      if (!confirmed) {
        return;
      }
    }
    await run(() => update(body));
  }

  const adminCheckbox = (
    <Checkbox value="ADMIN" disabled={selfAdmin}>
      {ROLE_LABELS.ADMIN}
    </Checkbox>
  );

  return (
    <Modal
      open
      title={props.mode === 'create' ? 'Новый пользователь' : 'Изменение пользователя'}
      okText={props.mode === 'create' ? 'Добавить' : 'Сохранить'}
      cancelText="Отмена"
      onOk={() => void onSubmit()}
      onCancel={props.onCancel}
      confirmLoading={saving}
      okButtonProps={{ disabled: !hasChanges }}
      destroyOnHidden
    >
      <Form layout="vertical" component="div" requiredMark={false}>
        {formError && <Alert type="error" showIcon title={formError} style={{ marginBottom: 16 }} />}
        {props.mode === 'create' ? (
          <Form.Item
            label="Email"
            htmlFor="user-email"
            validateStatus={emailError ? 'error' : undefined}
            help={emailError ?? undefined}
          >
            <Input
              id="user-email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              inputMode="email"
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
              autoFocus
            />
          </Form.Item>
        ) : (
          <Form.Item label="Email" htmlFor="user-email">
            <Input id="user-email" value={editing?.email} readOnly variant="filled" />
          </Form.Item>
        )}
        <Form.Item label="Имя" htmlFor="user-name">
          <Input
            id="user-name"
            value={fullName}
            maxLength={MAX_NAME_LENGTH}
            onChange={(event) => setFullName(event.target.value)}
          />
        </Form.Item>
        <Form.Item label="Роли" help={roles.length === 0 ? ADMIN_MESSAGES.noRolesHint : undefined}>
          <Checkbox.Group
            aria-label="Роли"
            value={roles}
            onChange={(values) => setRoles(assignable(values as string[]))}
          >
            <Flex gap="middle" wrap>
              <Checkbox value="USER">{ROLE_LABELS.USER}</Checkbox>
              {selfAdmin ? <Tooltip title={ADMIN_MESSAGES.selfAdmin}>{adminCheckbox}</Tooltip> : adminCheckbox}
            </Flex>
          </Checkbox.Group>
        </Form.Item>
        {props.mode === 'edit' && (
          <Form.Item label="Статус">
            <Flex align="center" gap="small">
              <Tooltip title={self ? ADMIN_MESSAGES.selfDisable : undefined}>
                <Switch
                  aria-label="Активен"
                  checked={active}
                  disabled={self && active}
                  onChange={setActive}
                />
              </Tooltip>
              <Typography.Text>{active ? 'Активен' : 'Отключён'}</Typography.Text>
            </Flex>
          </Form.Item>
        )}
        {props.mode === 'create' && (
          <Typography.Text type="secondary">
            Письмо с кодом не отправляется: пользователь войдёт сам, запросив код на свой email.
          </Typography.Text>
        )}
      </Form>
    </Modal>
  );
}
