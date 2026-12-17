import type { ReactNode } from 'react';
import { Navigate, Outlet, Route, Routes, useLocation, useSearchParams } from 'react-router';

import type { RoleCode } from '../api/types';
import { useAuth, useAuthenticatedSession } from '../auth/AuthProvider';
import { AUTH_MESSAGES } from '../auth/messages';
import { ADMIN_ROLES, DASHBOARD_ROLES, hasAnyRole } from '../auth/roles';
import { AdminLayout } from '../pages/admin/AdminLayout';
import { LoginPage } from '../pages/LoginPage';
import { NoAccessPage } from '../pages/NoAccessPage';
import { AppShell } from './AppShell';
import {
  AdminImportDetailsPage,
  AdminImportsPage,
  AdminIncidentsPage,
  AdminPeriodsPage,
  AdminPlansPage,
  AdminUsersPage,
  DashboardPage,
  LimitsPage,
  ReferencePage,
} from './lazyPages';
import { loginPath, ROUTES, safeReturnPath } from './returnPath';
import { RouteBoundary } from './RouteBoundary';
import { BootstrapErrorScreen, BootstrapScreen } from './StatusScreens';

/** Защищённая часть: без сессии — вход с возвратом; пока `/me` не ответил — экран загрузки. */
function RequireSession() {
  const { state, retryBootstrap } = useAuth();
  const location = useLocation();
  switch (state.status) {
    case 'bootstrapping':
      return <BootstrapScreen />;
    case 'unavailable':
      return <BootstrapErrorScreen error={state.error} onRetry={retryBootstrap} />;
    case 'unauthenticated': {
      // После явного выхода не возвращаемся в прежний раздел: следующий вход может быть чужим.
      const returnTo =
        state.reason === 'logged_out' ? null : `${location.pathname}${location.search}`;
      return <Navigate to={loginPath(returnTo)} replace />;
    }
    case 'authenticated':
      return <Outlet />;
  }
}

function LoginRoute() {
  const { state, retryBootstrap } = useAuth();
  const [params] = useSearchParams();
  switch (state.status) {
    case 'bootstrapping':
      return <BootstrapScreen />;
    case 'unavailable':
      return <BootstrapErrorScreen error={state.error} onRetry={retryBootstrap} />;
    case 'authenticated':
      return <Navigate to={safeReturnPath(params.get('next')) ?? ROUTES.dashboard} replace />;
    case 'unauthenticated':
      return (
        <LoginPage
          notice={state.reason === 'session_ended' ? AUTH_MESSAGES.sessionEnded : undefined}
        />
      );
  }
}

function ShellLayout() {
  return (
    <AppShell>
      <RouteBoundary>
        <Outlet />
      </RouteBoundary>
    </AppShell>
  );
}

/** Раздел по ролям. Это UX: API проверяет роль независимо (D63, D68). */
function RequireRoles({ roles, children }: { roles: readonly RoleCode[]; children: ReactNode }) {
  const { user } = useAuthenticatedSession();
  return hasAnyRole(user, roles) ? children : <NoAccessPage />;
}

/** Адреса этапа 7 (`/?year=2026&month=8`) ведут в Dashboard с тем же периодом. */
function RootRedirect() {
  const { search } = useLocation();
  return <Navigate to={`${ROUTES.dashboard}${search}`} replace />;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<RootRedirect />} />
      <Route path={ROUTES.login} element={<LoginRoute />} />
      <Route element={<RequireSession />}>
        <Route element={<ShellLayout />}>
          <Route
            path={ROUTES.dashboard}
            element={
              <RequireRoles roles={DASHBOARD_ROLES}>
                <DashboardPage />
              </RequireRoles>
            }
          />
          <Route
            path={ROUTES.reference}
            element={
              <RequireRoles roles={DASHBOARD_ROLES}>
                <ReferencePage />
              </RequireRoles>
            }
          />
          <Route
            path={ROUTES.limits}
            element={
              <RequireRoles roles={DASHBOARD_ROLES}>
                <LimitsPage />
              </RequireRoles>
            }
          />
          <Route
            path={ROUTES.admin}
            element={
              <RequireRoles roles={ADMIN_ROLES}>
                <AdminLayout />
              </RequireRoles>
            }
          >
            <Route index element={<Navigate to={ROUTES.adminUsers} replace />} />
            <Route path="users" element={<AdminUsersPage />} />
            <Route path="imports" element={<AdminImportsPage />} />
            <Route path="imports/:batchId" element={<AdminImportDetailsPage />} />
            <Route path="plans" element={<AdminPlansPage />} />
            <Route path="periods" element={<AdminPeriodsPage />} />
            <Route path="diagnostics" element={<AdminIncidentsPage />} />
          </Route>
          <Route path="*" element={<Navigate to={ROUTES.dashboard} replace />} />
        </Route>
      </Route>
    </Routes>
  );
}
