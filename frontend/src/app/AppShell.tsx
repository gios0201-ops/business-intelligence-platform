// Modified for the Nova BI demo edition. See NOTICE.
import { Flex, Grid, Menu, theme } from 'antd';
import type { MenuProps } from 'antd';
import type { ReactNode } from 'react';
import { useLocation, useNavigate } from 'react-router';

import { useAuthenticatedSession } from '../auth/AuthProvider';
import { ADMIN_ROLES, DASHBOARD_ROLES, hasAnyRole } from '../auth/roles';
import { APP_MAX_WIDTH, BRAND } from '../theme';
import { BrandMark } from './BrandMark';
import { ROUTES } from './returnPath';
import { UserMenu } from './UserMenu';

/** Раздел меню → адрес раздела. */
const SECTION_ROUTES: Readonly<Record<string, string>> = {
  dashboard: ROUTES.dashboard,
  reference: ROUTES.reference,
  limits: ROUTES.limits,
  admin: ROUTES.adminUsers,
};

/**
 * Оболочка аутентифицированной части: фирменный блок, разделы по ролям, меню пользователя.
 * Скрытый пункт меню — не защита: backend проверяет роль в каждом запросе API.
 */
export function AppShell({ children }: { children: ReactNode }) {
  const { token } = theme.useToken();
  const screens = Grid.useBreakpoint();
  const { user } = useAuthenticatedSession();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const section = pathname.startsWith(ROUTES.admin)
    ? 'admin'
    : pathname === ROUTES.dashboard
      ? 'dashboard'
      : pathname === ROUTES.reference
        ? 'reference'
        : pathname === ROUTES.limits
          ? 'limits'
          : null;

  const items: MenuProps['items'] = [
    ...(hasAnyRole(user, DASHBOARD_ROLES)
      ? [
          { key: 'dashboard', label: 'Dashboard' },
          { key: 'reference', label: 'Справка' },
          { key: 'limits', label: 'Лимиты' },
        ]
      : []),
    ...(hasAnyRole(user, ADMIN_ROLES) ? [{ key: 'admin', label: 'Администрирование' }] : []),
  ];
  const horizontalPadding = screens.md ? token.paddingLG : token.paddingSM;
  // На узком экране разделы — второй строкой: пункты не прячутся в «…».
  const compact = !screens.sm;

  return (
    <div style={{ minHeight: '100vh', color: token.colorText, fontFamily: token.fontFamily }}>
      <header
        style={{
          background: BRAND.surface,
          borderBottom: `1px solid ${token.colorBorderSecondary}`,
          boxShadow: '0 1px 2px rgba(22, 35, 61, 0.04)',
          position: 'sticky',
          top: 0,
          zIndex: 10,
        }}
      >
        <Flex
          align="center"
          wrap={compact}
          gap={compact ? 0 : 'large'}
          style={{
            maxWidth: APP_MAX_WIDTH,
            margin: '0 auto',
            padding: `${compact ? token.paddingXS : 0}px ${horizontalPadding}px 0`,
            minHeight: 64,
          }}
        >
          <Flex align="center" style={{ flex: compact ? 1 : undefined, paddingBlock: compact ? 4 : 10 }}>
            <BrandMark size={30} subtitle={import.meta.env.VITE_DEMO_MODE === 'true'
              ? 'Демо · Nova Industries' : undefined} />
          </Flex>
          <nav
            aria-label="Разделы"
            style={compact ? { order: 3, flexBasis: '100%', minWidth: 0 } : { flex: 1, minWidth: 0 }}
          >
            <Menu
              mode="horizontal"
              items={items}
              selectedKeys={section ? [section] : []}
              onClick={({ key }) => navigate(
                key === 'admin' && import.meta.env.VITE_DEMO_MODE === 'true' &&
                user.email === 'economist@nova.test'
                  ? ROUTES.adminImports : SECTION_ROUTES[key] ?? ROUTES.dashboard
              )}
              style={{ borderBottom: 'none', background: 'transparent' }}
            />
          </nav>
          <UserMenu />
        </Flex>
      </header>
      {children}
    </div>
  );
}
