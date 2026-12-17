import { Alert, App, Button, Card, Flex, Grid, Select, Table, Tag, Tooltip, Typography, theme } from 'antd';
import type { TableColumnsType } from 'antd';
import { useRef, useState } from 'react';
import { useSearchParams } from 'react-router';

import { activatePlanVersion, getPlanVersions } from '../../../api/adminPlans';
import { ApiError } from '../../../api/client';
import type { AdminPlanVersion } from '../../../api/types';
import { accessOutcome, useAccessError } from '../../../auth/useAccessError';
import { useApiResource } from '../../../hooks/useApiResource';
import { NoAccessPage } from '../../NoAccessPage';
import { periodText } from '../imports/importView';
import {
  activatedMessage,
  activationText,
  PLAN_MESSAGES,
  planErrorMessage,
  planStatusLabel,
} from './planMessages';

function asApiError(reason: unknown): ApiError {
  return reason instanceof ApiError ? reason : new ApiError('network');
}

function parseYear(value: string | null): number | null {
  return value && /^\d{4}$/.test(value) ? Number.parseInt(value, 10) : null;
}

/** Год по умолчанию: из адреса, иначе последний год с версиями, иначе последний год календаря. */
function chooseYear(requested: number | null, years: number[], versions: AdminPlanVersion[]): number | null {
  const known = new Set([...years, ...versions.map((version) => version.year)]);
  if (requested !== null && known.has(requested)) {
    return requested;
  }
  const withVersions = versions.map((version) => version.year);
  const candidates = withVersions.length > 0 ? withVersions : years;
  return candidates.length > 0 ? Math.max(...candidates) : null;
}

/**
 * Версии плана: покрытие, признак использования в Dashboard и явная активация. Применение
 * данных плана версию не активирует; вернуть прежний план — активировать прежнюю версию.
 */
export function AdminPlansPage() {
  const { message, modal } = App.useApp();
  const { token } = theme.useToken();
  const screens = Grid.useBreakpoint();
  const compact = !screens.md;
  const [params, setParams] = useSearchParams();
  const resource = useApiResource('plan-versions', getPlanVersions);
  const [actionError, setActionError] = useState<ApiError | null>(null);
  const [pendingId, setPendingId] = useState<number | null>(null);
  const inFlight = useRef(false);

  const access = useAccessError(actionError ?? resource.error);
  if (access === 'forbidden') {
    return <NoAccessPage />;
  }
  if (resource.error && !access) {
    return (
      <Alert
        type="error"
        showIcon
        title={PLAN_MESSAGES.loadFailed}
        description={planErrorMessage(resource.error)}
        action={
          <Button size="small" onClick={resource.reload}>
            Повторить
          </Button>
        }
      />
    );
  }

  const data = resource.data;
  const year = data ? chooseYear(parseYear(params.get('year')), data.years, data.items) : null;
  const yearOptions = data
    ? [...new Set([...data.years, ...data.items.map((version) => version.year)])].sort((a, b) => b - a)
    : [];
  const versions = data && year !== null ? data.items.filter((version) => version.year === year) : [];
  const current = versions.find((version) => version.is_active) ?? null;

  async function activate(version: AdminPlanVersion) {
    if (inFlight.current) {
      return;
    }
    const confirmed = await modal.confirm({
      title: 'Использовать эту версию?',
      okText: PLAN_MESSAGES.activate,
      cancelText: 'Отмена',
      content: (
        <Flex vertical gap={6}>
          <span>{activationText(version, current)}</span>
          {!version.coverage.is_complete && (
            <Typography.Text type="warning">{PLAN_MESSAGES.incomplete}</Typography.Text>
          )}
        </Flex>
      ),
    });
    if (!confirmed || inFlight.current) {
      return;
    }
    inFlight.current = true;
    setPendingId(version.id);
    try {
      const activated = await activatePlanVersion(version.id);
      message.success(activatedMessage(activated));
    } catch (reason: unknown) {
      const apiError = asApiError(reason);
      if (accessOutcome(apiError)) {
        setActionError(apiError);
        return;
      }
      message.error(planErrorMessage(apiError));
    } finally {
      inFlight.current = false;
      setPendingId(null);
    }
    resource.reload();
  }

  function coverageView(version: AdminPlanVersion) {
    const { coverage } = version;
    if (!version.has_applied_data) {
      return (
        <Flex vertical gap={2}>
          <Typography.Text type="secondary">{PLAN_MESSAGES.noData}</Typography.Text>
          {!version.is_active && (
            <Typography.Text type="secondary">{PLAN_MESSAGES.notReady}</Typography.Text>
          )}
        </Flex>
      );
    }
    return (
      <Flex vertical gap={2}>
        <span>
          {coverage.first_period && coverage.last_period
            ? periodText(coverage.first_period, coverage.last_period)
            : '—'}{' '}
          · {coverage.covered_months} из 12 мес.
        </span>
        {!coverage.is_complete && (
          <Typography.Text type="warning">{PLAN_MESSAGES.incomplete}</Typography.Text>
        )}
      </Flex>
    );
  }

  function activeView(version: AdminPlanVersion) {
    return version.is_active ? (
      <Tag color="success">✓ {PLAN_MESSAGES.inUse}</Tag>
    ) : (
      <Typography.Text type="secondary">Нет</Typography.Text>
    );
  }

  function actionView(version: AdminPlanVersion) {
    if (version.is_active) {
      return <Typography.Text strong>{PLAN_MESSAGES.inUse}</Typography.Text>;
    }
    const button = (
      <Button
        size="small"
        type="primary"
        disabled={!version.can_activate || pendingId !== null}
        loading={pendingId === version.id}
        onClick={() => void activate(version)}
      >
        {PLAN_MESSAGES.useVersion}
      </Button>
    );
    return version.can_activate ? (
      button
    ) : (
      <Tooltip title={PLAN_MESSAGES.notReady}>
        <span>{button}</span>
      </Tooltip>
    );
  }

  const columns: TableColumnsType<AdminPlanVersion> = [
    { title: 'Код версии', dataIndex: 'code', render: (code: string) => <Typography.Text strong>{code}</Typography.Text> },
    { title: 'Название', dataIndex: 'name' },
    { title: 'Статус', dataIndex: 'status', render: (status: string) => planStatusLabel(status) },
    { title: 'Покрытие', key: 'coverage', render: (_: unknown, version) => coverageView(version) },
    { title: 'Активна', key: 'active', render: (_: unknown, version) => activeView(version) },
    { title: 'Действия', key: 'actions', render: (_: unknown, version) => actionView(version) },
  ];

  const compactColumns: TableColumnsType<AdminPlanVersion> = [
    {
      title: 'Версия',
      key: 'version',
      render: (_: unknown, version) => (
        <Flex vertical gap={4}>
          <Flex gap={6} wrap align="center">
            <Typography.Text strong style={{ wordBreak: 'break-all' }}>
              {version.code}
            </Typography.Text>
            {version.is_active && activeView(version)}
          </Flex>
          <span>{version.name}</span>
          <Typography.Text type="secondary">{planStatusLabel(version.status)}</Typography.Text>
          {coverageView(version)}
          <div>{actionView(version)}</div>
        </Flex>
      ),
    },
  ];

  return (
    <Flex vertical gap="middle">
      <Flex gap="small" align="center" wrap>
        <Typography.Text>Год</Typography.Text>
        <Select<number>
          aria-label="Год"
          value={year ?? undefined}
          style={{ width: 120 }}
          loading={resource.loading && !data}
          options={yearOptions.map((value) => ({ value, label: String(value) }))}
          onChange={(value) => setParams({ year: String(value) }, { replace: true })}
        />
      </Flex>

      {data && year !== null && versions.length > 0 && !current && (
        <Alert type="info" showIcon title={PLAN_MESSAGES.noActive} />
      )}
      {current && !current.has_applied_data && (
        <Alert type="warning" showIcon title={PLAN_MESSAGES.activeWithoutData} />
      )}

      <Card size="small" styles={{ body: { padding: 0 } }}>
        <Table<AdminPlanVersion>
          rowKey="id"
          size="middle"
          columns={compact ? compactColumns : columns}
          dataSource={versions}
          loading={resource.loading}
        // Активная версия выделена фоном и текстовой меткой «Используется», не только цветом.
          onRow={(version) => (version.is_active ? { style: { background: token.colorSuccessBg } } : {})}
          scroll={compact ? undefined : { x: 900 }}
          pagination={false}
          locale={{ emptyText: PLAN_MESSAGES.noVersions }}
        />
      </Card>
    </Flex>
  );
}
