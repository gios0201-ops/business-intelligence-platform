// Modified for the Nova BI demo edition. See NOTICE.
import { Flex, Grid, Tabs, Typography, theme } from 'antd';
import { Outlet, useLocation, useNavigate } from 'react-router';

import { useAuthenticatedSession } from '../../auth/AuthProvider';
import { ROUTES } from '../../app/returnPath';
import { RouteBoundary } from '../../app/RouteBoundary';
import { APP_MAX_WIDTH } from '../../theme';

const SECTIONS = [
  { key: 'users', label: 'Пользователи', path: ROUTES.adminUsers },
  { key: 'imports', label: 'Загрузка данных', path: ROUTES.adminImports },
  { key: 'plans', label: 'Версии плана', path: ROUTES.adminPlans },
  { key: 'periods', label: 'Периоды', path: ROUTES.adminPeriods },
  { key: 'incidents', label: 'Диагностика', path: ROUTES.adminIncidents },
] as const;

/** Раздел администрирования: вкладки подразделов. */
export function AdminLayout() {
  const { token } = theme.useToken();
  const { user } = useAuthenticatedSession();
  const economist = import.meta.env.VITE_DEMO_MODE === 'true' && user.email === 'economist@nova.test';
  const sections = SECTIONS.filter(s => !economist || (s.key !== 'users' && s.key !== 'incidents'));
  const screens = Grid.useBreakpoint();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const active = SECTIONS.find((section) => pathname.startsWith(section.path))?.key ?? 'users';

  return (
    <main
      style={{
        padding: screens.md ? token.paddingLG : token.paddingSM,
        maxWidth: APP_MAX_WIDTH,
        margin: '0 auto',
      }}
    >
      <Flex vertical gap="small">
        <Typography.Title level={3} style={{ margin: 0 }}>
          Администрирование
        </Typography.Title>
        <Tabs
          size="large"
          activeKey={active}
          onChange={(key) => {
            const section = SECTIONS.find((item) => item.key === key);
            if (section) {
              navigate(section.path);
            }
          }}
          items={sections.map(({ key, label }) => ({ key, label }))}
        />
        {/* Вкладки остаются на месте, пока загружается chunk подраздела. */}
        <RouteBoundary>
          <Outlet />
        </RouteBoundary>
      </Flex>
    </main>
  );
}
