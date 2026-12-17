// Modified for the Nova BI demo edition. See NOTICE.
import { Button, Flex, Result, Spin, Typography, theme } from 'antd';
import type { ReactNode } from 'react';

import type { ApiError } from '../api/client';
import { AUTH_MESSAGES, authErrorMessage } from '../auth/messages';

function FullScreen({ children }: { children: ReactNode }) {
  const { token } = theme.useToken();
  return (
    <Flex
      vertical
      align="center"
      justify="center"
      gap="middle"
      style={{
        minHeight: '100vh',
        padding: token.paddingLG,
        boxSizing: 'border-box',
        background: token.colorBgLayout,
        fontFamily: token.fontFamily,
      }}
    >
      {children}
    </Flex>
  );
}

/** Пока `/me` не ответил: ни форма входа, ни Dashboard не показываются. */
export function BootstrapScreen() {
  return (
    <FullScreen>
      <Typography.Title level={3} style={{ margin: 0 }}>
        Nova BI
      </Typography.Title>
      <Spin aria-label="Проверка сессии" description="Загрузка…">
        <div style={{ width: 120, height: 48 }} />
      </Spin>
    </FullScreen>
  );
}

/** `/me` не ответил из-за сети или ошибки сервера: неизвестно, есть ли сессия, — не показываем вход. */
export function BootstrapErrorScreen({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const title = authErrorMessage(error);
  return (
    <FullScreen>
      <Result
        status="warning"
        title={title}
        subTitle={title === AUTH_MESSAGES.network ? 'Проверьте подключение.' : 'Попробуйте позже.'}
        extra={
          <Button type="primary" onClick={onRetry}>
            Повторить
          </Button>
        }
      />
    </FullScreen>
  );
}
