import { Alert, Button, Flex, Result, Typography } from 'antd';
import { useLocation, useNavigate } from 'react-router';

import { useAuthenticatedSession } from '../auth/AuthProvider';
import { AUTH_MESSAGES } from '../auth/messages';
import { DASHBOARD_ROLES, hasAnyRole } from '../auth/roles';
import { useLogout } from '../auth/useLogout';
import { ROUTES } from '../app/returnPath';

/**
 * Пользователь вошёл, но раздел ему недоступен (нет роли или API ответил 403). Это не форма
 * входа: сессия действительна, повторный вход ничего не изменит.
 */
export function NoAccessPage() {
  const { user } = useAuthenticatedSession();
  const { logout, loading, error } = useLogout();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const canOpenDashboard = pathname !== ROUTES.dashboard && hasAnyRole(user, DASHBOARD_ROLES);

  return (
    <Result
      status="403"
      title="Нет доступа"
      subTitle={
        <Flex vertical gap={4} align="center">
          <span>{AUTH_MESSAGES.noAccess}</span>
          {user.roles.length === 0 && <span>Роли учётной записи не назначены.</span>}
          <Typography.Text type="secondary" style={{ wordBreak: 'break-all' }}>
            {user.email}
          </Typography.Text>
        </Flex>
      }
      extra={
        <Flex vertical gap="small" align="center">
          {error && <Alert type="error" showIcon title={error} />}
          <Flex wrap gap="small" justify="center">
            {canOpenDashboard && (
              <Button type="primary" onClick={() => navigate(ROUTES.dashboard)}>
                Перейти к Dashboard
              </Button>
            )}
            <Button loading={loading} onClick={() => void logout()}>
              Выйти
            </Button>
          </Flex>
        </Flex>
      }
    />
  );
}
