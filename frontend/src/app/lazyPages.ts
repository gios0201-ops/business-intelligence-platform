/**
 * Страницы, которые загружаются по требованию (этап 13C). Вход и оболочка остаются в основном
 * chunk: экран входа не тянет ECharts, Dashboard и код администрирования.
 *
 * Группировка — по разделам, а не по компонентам: Dashboard; справка; лимиты; пользователи; загрузки
 * (список и карточка вместе); версии плана; периоды.
 */

import { lazyPage } from './chunkRecovery';

export const AdminIncidentsPage = lazyPage(
  () => import('../pages/admin/AdminIncidentsPage'),
  (module) => module.AdminIncidentsPage,
);

export const DashboardPage = lazyPage(
  () => import('../pages/DashboardPage'),
  (module) => module.DashboardPage,
);

export const ReferencePage = lazyPage(
  () => import('../pages/ReferencePage'),
  (module) => module.ReferencePage,
);

export const LimitsPage = lazyPage(
  () => import('../pages/LimitsPage'),
  (module) => module.LimitsPage,
);

export const AdminUsersPage = lazyPage(
  () => import('../pages/admin/AdminUsersPage'),
  (module) => module.AdminUsersPage,
);

export const AdminImportsPage = lazyPage(
  () => import('../pages/admin/imports'),
  (module) => module.AdminImportsPage,
);

export const AdminImportDetailsPage = lazyPage(
  () => import('../pages/admin/imports'),
  (module) => module.AdminImportDetailsPage,
);

export const AdminPlansPage = lazyPage(
  () => import('../pages/admin/plans/AdminPlansPage'),
  (module) => module.AdminPlansPage,
);

export const AdminPeriodsPage = lazyPage(
  () => import('../pages/admin/periods/AdminPeriodsPage'),
  (module) => module.AdminPeriodsPage,
);
