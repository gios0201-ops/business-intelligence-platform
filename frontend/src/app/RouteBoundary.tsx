import { Button, Flex, Result, Spin } from 'antd';
import { Component, Suspense, type ErrorInfo, type ReactNode } from 'react';

export const ROUTE_MESSAGES = {
  loading: 'Загрузка раздела…',
  failedTitle: 'Не удалось загрузить раздел',
  failedHint: 'Возможно, приложение обновилось. Обновите страницу.',
  reload: 'Обновить страницу',
} as const;

function RouteLoading() {
  return (
    <Flex justify="center" align="center" style={{ minHeight: 240 }}>
      <Spin aria-label={ROUTE_MESSAGES.loading} description={ROUTE_MESSAGES.loading}>
        <div style={{ width: 120, height: 48 }} />
      </Spin>
    </Flex>
  );
}

interface BoundaryState {
  failed: boolean;
}

/** Ошибка загрузки раздела не роняет оболочку: остаются меню и выход, есть кнопка обновления. */
class RouteErrorBoundary extends Component<
  { children: ReactNode; onReload: () => void },
  BoundaryState
> {
  state: BoundaryState = { failed: false };

  static getDerivedStateFromError(): BoundaryState {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Без подробностей ответа и данных: только факт сбоя загрузки раздела.
    console.error('Route failed to load', error.name, info.componentStack?.split('\n')[1]?.trim());
  }

  render() {
    if (this.state.failed) {
      return (
        <Result
          status="warning"
          title={ROUTE_MESSAGES.failedTitle}
          subTitle={ROUTE_MESSAGES.failedHint}
          extra={
            <Button type="primary" onClick={this.props.onReload}>
              {ROUTE_MESSAGES.reload}
            </Button>
          }
        />
      );
    }
    return this.props.children;
  }
}

/** Граница раздела: индикатор, пока загружается chunk страницы, и понятная ошибка при сбое. */
export function RouteBoundary({
  children,
  onReload = () => window.location.reload(),
}: {
  children: ReactNode;
  onReload?: () => void;
}) {
  return (
    <RouteErrorBoundary onReload={onReload}>
      <Suspense fallback={<RouteLoading />}>{children}</Suspense>
    </RouteErrorBoundary>
  );
}
