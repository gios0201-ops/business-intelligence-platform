import { Alert, Avatar, Button, Flex, Grid, Popover, Tag, Typography } from 'antd';
import { useState } from 'react';

import { useAuthenticatedSession } from '../auth/AuthProvider';
import { displayName, roleLabel } from '../auth/roles';
import { useLogout } from '../auth/useLogout';

/** Меню пользователя: имя или email, роли, выход. Внутренние идентификаторы не показываются. */
export function UserMenu() {
  const { user } = useAuthenticatedSession();
  const { logout, loading, error } = useLogout();
  const [open, setOpen] = useState(false);
  const screens = Grid.useBreakpoint();
  const name = displayName(user);

  const content = (
    <Flex vertical gap="small" style={{ width: 260, maxWidth: 'calc(100vw - 48px)' }}>
      {user.full_name?.trim() && <Typography.Text strong>{user.full_name}</Typography.Text>}
      <Typography.Text type="secondary" style={{ wordBreak: 'break-all' }}>
        {user.email}
      </Typography.Text>
      <Flex wrap gap={4} aria-label="Роли">
        {user.roles.length > 0 ? (
          user.roles.map((role) => <Tag key={role}>{roleLabel(role)}</Tag>)
        ) : (
          <Typography.Text type="secondary">Роли не назначены</Typography.Text>
        )}
      </Flex>
      {error && <Alert type="error" showIcon title={error} />}
      <Button danger block loading={loading} onClick={() => void logout()}>
        Выйти
      </Button>
    </Flex>
  );

  return (
    <Popover
      trigger="click"
      placement="bottomRight"
      open={open}
      onOpenChange={(next) => setOpen(next || loading)}
      content={content}
    >
      <Button type="text" aria-label="Меню пользователя" style={{ height: 'auto', padding: '4px 8px' }}>
        <Flex align="center" gap="small">
          <Avatar size="small">{name.slice(0, 1).toUpperCase()}</Avatar>
          {screens.md && (
            <Typography.Text ellipsis style={{ maxWidth: 220 }}>
              {name}
            </Typography.Text>
          )}
        </Flex>
      </Button>
    </Popover>
  );
}
