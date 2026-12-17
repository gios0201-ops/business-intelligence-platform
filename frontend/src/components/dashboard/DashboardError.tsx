import { Button, Result } from 'antd';
import type { ResultProps } from 'antd';

import type { ApiError } from '../../api/client';

interface ErrorView {
  status: ResultProps['status'];
  title: string;
  subTitle: string;
  retry: boolean;
}

/** Понятный текст вместо деталей HTTP: коды и тела ответов пользователю не показываются. */
export function describeError(error: ApiError): ErrorView {
  if (error.kind === 'network') {
    return {
      status: 'warning',
      title: 'Нет связи с сервером',
      subTitle: 'Проверьте подключение и повторите попытку.',
      retry: true,
    };
  }
  switch (error.code) {
    case 'YEAR_NOT_AVAILABLE':
      return {
        status: 'warning',
        title: 'Данные за выбранный год недоступны',
        subTitle: 'Выберите другой год.',
        retry: false,
      };
    case 'DATA_STATE_INCONSISTENT':
      return {
        status: 'error',
        title: 'Данные Dashboard временно недоступны',
        subTitle: 'Обнаружено несогласованное состояние данных. Обратитесь к администратору системы.',
        retry: true,
      };
    default:
      return {
        status: 'error',
        title: 'Не удалось загрузить данные Dashboard',
        subTitle: 'Попробуйте повторить запрос позже.',
        retry: true,
      };
  }
}

export function DashboardError({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const view = describeError(error);
  return (
    <Result
      status={view.status}
      title={view.title}
      subTitle={view.subTitle}
      extra={
        view.retry ? (
          <Button type="primary" onClick={onRetry}>
            Повторить
          </Button>
        ) : undefined
      }
    />
  );
}
