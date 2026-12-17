import {
  Alert,
  App,
  Button,
  Card,
  Descriptions,
  Flex,
  Grid,
  Segmented,
  Table,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import type { DescriptionsProps, TableColumnsType } from 'antd';
import { useState } from 'react';
import { Link, useParams } from 'react-router';

import {
  applyImport,
  deleteImportFile,
  getImport,
  getImportCatalog,
} from '../../../api/adminImports';
import { ApiError } from '../../../api/client';
import type { ImportDetails, ImportIssue, ImportSummaryLine } from '../../../api/types';
import { planVersionsPath, ROUTES } from '../../../app/returnPath';
import { accessOutcome, useAccessError } from '../../../auth/useAccessError';
import { useApiResource } from '../../../hooks/useApiResource';
import { formatInteger, formatMoney } from '../../../utils/formatters';
import { formatPeriod } from '../../../utils/periods';
import { NoAccessPage } from '../../NoAccessPage';
import {
  applyBlockText,
  DIMENSION_LABELS,
  fileDeleteBlockText,
  IMPORT_MESSAGES,
  importErrorMessage,
  MEASURE_LABELS,
  rollbackBlockText,
  rollbackErrorMessage,
  SEVERITY_VIEW,
  SOURCE_LABELS,
  humanMessage,
  issueExplanation,
} from './importMessages';
import { LimitsPreviewCard } from './LimitsPreview';
import { ApplyDialog } from './ApplyDialog';
import { RollbackDialog } from './RollbackDialog';
import { DATE_FORMAT, datasetTitle, periodList, periodText, StatusTag } from './importView';

type IssueFilter = 'all' | 'ERROR' | 'WARNING';
type KeyedIssue = ImportIssue & { key: number };

const ISSUES_PAGE_SIZE = 20;
const DATE_ONLY = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short' });

function asApiError(reason: unknown): ApiError {
  return reason instanceof ApiError ? reason : new ApiError('network');
}

function dateTime(value: string | null, who: string | null = null): string {
  if (!value) {
    return '—';
  }
  const at = DATE_FORMAT.format(new Date(value));
  return who ? `${at}, ${who}` : at;
}

function parseBatchId(value: string | undefined): number | null {
  return value && /^[1-9]\d{0,15}$/.test(value) ? Number.parseInt(value, 10) : null;
}

/**
 * Карточка загрузки: метаданные, счётчики, сводка, замечания проверки, применение и откат.
 * Решения о возможности операций принимает backend (`can_apply`, `can_rollback`); интерфейс
 * показывает причину и повторно запрашивает карточку после каждой операции или отказа.
 */
export function AdminImportDetailsPage() {
  const { message, modal } = App.useApp();
  const screens = Grid.useBreakpoint();
  const compact = !screens.md;
  const batchId = parseBatchId(useParams().batchId);

  const resource = useApiResource(batchId === null ? null : `import-${batchId}`, (signal) =>
    getImport(batchId ?? 0, signal),
  );
  const catalog = useApiResource('catalog', getImportCatalog);
  const [actionError, setActionError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState<'apply' | 'delete-file' | null>(null);
  const [applyOpen, setApplyOpen] = useState(false);
  const [rollbackOpen, setRollbackOpen] = useState(false);
  const [issueFilter, setIssueFilter] = useState<IssueFilter>('all');

  const access = useAccessError(actionError ?? resource.error);
  if (access === 'forbidden') {
    return <NoAccessPage />;
  }

  const back = <Link to={ROUTES.adminImports}>← История загрузок</Link>;
  if (batchId === null || resource.error?.code === 'IMPORT_NOT_FOUND') {
    return (
      <Flex vertical gap="small">
        {back}
        <Alert type="warning" showIcon title={IMPORT_MESSAGES.notFound} />
      </Flex>
    );
  }
  if (resource.error && !access) {
    return (
      <Flex vertical gap="small">
        {back}
        <Alert
          type="error"
          showIcon
          title="Не удалось загрузить загрузку"
          description={importErrorMessage(resource.error)}
          action={
            <Button size="small" onClick={resource.reload}>
              Повторить
            </Button>
          }
        />
      </Flex>
    );
  }
  const details = resource.data;
  if (!details || details.batch_id !== batchId) {
    return (
      <Flex vertical gap="small">
        {back}
        <Typography.Text type="secondary">Загрузка…</Typography.Text>
      </Flex>
    );
  }

  /** Ошибка операции: доступ — общей обработкой, остальное — сообщение и свежая карточка. */
  function failed(reasonValue: unknown) {
    const apiError = asApiError(reasonValue);
    if (accessOutcome(apiError)) {
      setActionError(apiError);
      return;
    }
    message.error(importErrorMessage(apiError));
    resource.reload();
  }

  async function apply(current: ImportDetails) {
    setApplyOpen(false);
    setBusy('apply');
    try {
      resource.setData(await applyImport(current.batch_id));
      message.success(IMPORT_MESSAGES.applied);
    } catch (reasonValue: unknown) {
      failed(reasonValue);
    } finally {
      setBusy(null);
    }
  }

  async function deleteFile(current: ImportDetails) {
    const confirmed = await modal.confirm({
      title: 'Удалить файл из хранилища?',
      okText: 'Удалить файл',
      okButtonProps: { danger: true },
      cancelText: 'Отмена',
      content: (
        <Flex vertical gap={6}>
          <span>
            Файл будет полностью удалён из файлового хранилища. Импортированные данные, история
            версий и аудит останутся.
          </span>
          <span>Скачать оригинал после удаления будет невозможно.</span>
        </Flex>
      ),
    });
    if (!confirmed) {
      return;
    }
    setBusy('delete-file');
    try {
      const result = await deleteImportFile(current.batch_id);
      resource.setData(result.details);
      message.success(
        result.changed ? IMPORT_MESSAGES.fileDeleted : IMPORT_MESSAGES.fileAlreadyDeleted,
      );
    } catch (reasonValue: unknown) {
      failed(reasonValue);
    } finally {
      setBusy(null);
    }
  }

  const applyReason = applyBlockText(details.apply_block_reason);
  const rollbackReason = rollbackBlockText(details.rollback_block_reason);
  const showApply = details.status === 'VALIDATED';
  const showRollback = details.status === 'APPLIED' || details.status === 'SUPERSEDED';

  const applyButton = (
    <Button
      type="primary"
      disabled={!details.can_apply || busy !== null}
      loading={busy === 'apply'}
      onClick={() => setApplyOpen(true)}
    >
      Применить данные
    </Button>
  );
  const rollbackButton = (
    <Button
      danger
      disabled={!details.can_rollback || busy !== null}
      onClick={() => setRollbackOpen(true)}
    >
      Откатить
    </Button>
  );
  const deleteFileButton = (
    <Button
      danger
      disabled={!details.can_delete_file || busy !== null}
      loading={busy === 'delete-file'}
      onClick={() => void deleteFile(details)}
    >
      Удалить файл
    </Button>
  );

  const metadata: DescriptionsProps['items'] = [
    { key: 'dataset', label: 'Тип данных', children: datasetTitle(catalog.data, details.dataset_type) },
    {
      key: 'file',
      label: 'Файл',
      children: details.file_deleted
        ? `${details.original_filename ?? '—'} — файл удалён из хранилища`
        : (details.original_filename ?? '—'),
    },
    { key: 'period', label: 'Период', children: periodText(details.period_from, details.period_to) },
    { key: 'uploaded', label: 'Загружено', children: dateTime(details.created_at, details.created_by) },
    { key: 'validated', label: 'Проверено', children: dateTime(details.validated_at) },
    { key: 'applied', label: 'Применено', children: dateTime(details.applied_at, details.applied_by) },
    {
      key: 'source',
      label: 'Источник',
      children: SOURCE_LABELS[details.source_system] ?? details.source_system,
    },
    ...(details.plan_version
      ? [
          {
            key: 'plan',
            label: 'Версия плана',
            children: `${details.plan_version.name} (${details.plan_version.code}) — ${
              details.plan_version.status === 'ACTIVE'
                ? IMPORT_MESSAGES.planVersionInUse
                : IMPORT_MESSAGES.planVersionNotInUse
            }`,
          },
        ]
      : []),
    ...(details.active_periods.length > 0
      ? [{ key: 'active', label: 'Активна в периодах', children: periodList(details.active_periods) }]
      : []),
  ];

  const counts: DescriptionsProps['items'] = [
    { key: 'source', label: 'Строк в файле', children: formatInteger(details.counts.source_rows) },
    { key: 'accepted', label: 'Принято', children: formatInteger(details.counts.accepted_rows) },
    { key: 'rejected', label: 'С ошибками', children: formatInteger(details.counts.rejected_rows) },
    { key: 'skipped', label: 'Пустых строк', children: formatInteger(details.counts.skipped_rows) },
    { key: 'errors', label: 'Ошибок', children: formatInteger(details.counts.errors) },
    { key: 'warnings', label: 'Предупреждений', children: formatInteger(details.counts.warnings) },
  ];

  return (
    <Flex vertical gap="middle">
      <Flex vertical gap={4}>
        {back}
        <Flex gap="small" wrap align="center" justify="space-between">
          <Flex gap="small" wrap align="center">
            <Typography.Title level={4} style={{ margin: 0 }}>
              Загрузка № {details.batch_id}
            </Typography.Title>
            <StatusTag
              status={details.status}
              apply={{ canApply: details.can_apply, blockReason: details.apply_block_reason }}
            />
          </Flex>
          <Flex gap="small" wrap>
            {showApply &&
              (applyReason ? <Tooltip title={applyReason}><span>{applyButton}</span></Tooltip> : applyButton)}
            {showRollback &&
              (rollbackReason ? (
                <Tooltip title={rollbackReason}>
                  <span>{rollbackButton}</span>
                </Tooltip>
              ) : (
                rollbackButton
              ))}
            {details.can_delete_file ? (
              deleteFileButton
            ) : (
              <Tooltip title={fileDeleteBlockText(details.file_delete_block_reason)}>
                <span>{deleteFileButton}</span>
              </Tooltip>
            )}
          </Flex>
        </Flex>
      </Flex>

      <DetailsNotices details={details} />

      <Card size="small" title="Сведения">
        <Descriptions size="small" column={compact ? 1 : 2} items={metadata} />
      </Card>
      <Card size="small" title="Строки и замечания">
        <Descriptions size="small" column={compact ? 2 : 6} layout="vertical" items={counts} />
      </Card>
      {details.summary && <SummaryCard details={details} compact={compact} />}
      {details.summary?.limits && <LimitsPreviewCard limits={details.summary.limits} compact={compact} />}
      <IssuesCard
        issues={details.issues}
        filter={issueFilter}
        onFilter={setIssueFilter}
        compact={compact}
      />

      <ApplyDialog
        open={applyOpen}
        details={details}
        catalog={catalog.data}
        busy={busy === 'apply'}
        onCancel={() => setApplyOpen(false)}
        onConfirm={() => void apply(details)}
      />

      <RollbackDialog
        batchId={rollbackOpen ? details.batch_id : null}
        catalog={catalog.data}
        onClose={() => setRollbackOpen(false)}
        onRolledBack={(next) => {
          setRollbackOpen(false);
          resource.setData(next);
          message.success(IMPORT_MESSAGES.rolledBack);
        }}
        onFailed={(error) => {
          setRollbackOpen(false);
          if (accessOutcome(error)) {
            setActionError(error);
            return;
          }
          message.error(rollbackErrorMessage(error));
          resource.reload();
        }}
      />
    </Flex>
  );
}

function DetailsNotices({ details }: { details: ImportDetails }) {
  const notices = [];
  if (details.apply_block_reason === 'PENDING_BUSINESS_CONFIRMATION') {
    notices.push(
      <Alert key="limits" type="info" showIcon title={IMPORT_MESSAGES.limitsPending} description={IMPORT_MESSAGES.limitsHint} />,
    );
  }
  if (details.closed_periods.length > 0 && details.status === 'VALIDATED') {
    notices.push(
      <Alert
        key="closed"
        type="warning"
        showIcon
        title={IMPORT_MESSAGES.periodClosed}
        description={`Закрытые периоды: ${periodList(details.closed_periods)}`}
      />,
    );
  }
  if (details.apply_block_reason === 'HAS_ERRORS') {
    notices.push(<Alert key="errors" type="error" showIcon title={IMPORT_MESSAGES.hasErrors} />);
  }
  if (details.status === 'VALIDATED' && details.can_apply) {
    notices.push(<Alert key="pending" type="info" showIcon title={IMPORT_MESSAGES.notApplied} />);
  }
  if (details.status === 'VALIDATED' && details.replaced_versions.length > 0) {
    notices.push(
      <Alert
        key="replaced"
        type="warning"
        showIcon
        title={IMPORT_MESSAGES.replaced}
        description={details.replaced_versions
          .map((version) => `${formatPeriod(version.period)} (загрузка № ${version.batch_id})`)
          .join(', ')}
      />,
    );
  }
  if (details.plan_version && details.plan_version.status !== 'ACTIVE') {
    // Применение и активация версии — два отдельных действия: здесь только переход к версиям.
    const applied = details.status === 'APPLIED' || details.status === 'SUPERSEDED';
    notices.push(
      <Alert
        key="plan"
        type={applied ? 'warning' : 'info'}
        showIcon
        title={applied ? IMPORT_MESSAGES.planAppliedNotActive : IMPORT_MESSAGES.planVersionInactive}
        description={`Версия плана ${details.plan_version.code} за ${details.plan_version.year} год.`}
        action={
          <Link to={planVersionsPath(details.plan_version.year)}>{IMPORT_MESSAGES.goToPlanVersions}</Link>
        }
      />,
    );
  }
  if (details.status === 'APPLIED' && details.rollback_block_reason === 'PERIOD_CLOSED') {
    notices.push(
      <Alert
        key="closed-rollback"
        type="warning"
        showIcon
        title={IMPORT_MESSAGES.rollbackPeriodClosed}
        description={`Закрытые периоды: ${periodList(details.closed_periods)}`}
      />,
    );
  }
  return notices.length > 0 ? <Flex vertical gap="small">{notices}</Flex> : null;
}

function SummaryCard({ details, compact }: { details: ImportDetails; compact: boolean }) {
  const summary = details.summary;
  if (!summary) {
    return null;
  }
  const measure = summary.measure;
  const columns: TableColumnsType<ImportSummaryLine> = [
    {
      title: DIMENSION_LABELS[summary.dimension],
      dataIndex: 'label',
      render: (value: string | null) =>
        value ?? <Typography.Text type="secondary">Без площадки</Typography.Text>,
    },
    ...(measure
      ? [
          {
            title: MEASURE_LABELS[measure],
            dataIndex: 'amount_rub',
            align: 'right' as const,
            render: (value: string | null) => formatMoney(value),
          },
        ]
      : []),
    {
      title: measure ? 'Строк' : 'Значений',
      dataIndex: 'values',
      align: 'right',
      render: (value: number) => formatInteger(value),
    },
  ];
  return (
    <Card size="small" title="Сводка файла">
      <Flex vertical gap="small">
        <Typography.Text>
          Периоды: {periodList(summary.periods)}
          {summary.as_of_dates.length > 0 &&
            ` · дата актуальности: ${summary.as_of_dates.map((value) => DATE_ONLY.format(new Date(value))).join(', ')}`}
          {summary.empty_values > 0 && ` · не предоставлено значений: ${formatInteger(summary.empty_values)}`}
        </Typography.Text>
        <Table<ImportSummaryLine>
          rowKey={(line) => line.label ?? '—'}
          size="small"
          columns={columns}
          dataSource={summary.lines}
          pagination={false}
          scroll={compact ? undefined : { x: 480 }}
          summary={() =>
            measure && summary.total_amount_rub !== null ? (
              <Table.Summary.Row>
                <Table.Summary.Cell index={0}>
                  <Typography.Text strong>Итого</Typography.Text>
                </Table.Summary.Cell>
                <Table.Summary.Cell index={1} align="right">
                  <Typography.Text strong>{formatMoney(summary.total_amount_rub)}</Typography.Text>
                </Table.Summary.Cell>
                <Table.Summary.Cell index={2} align="right">
                  {formatInteger(summary.lines.reduce((total, line) => total + line.values, 0))}
                </Table.Summary.Cell>
              </Table.Summary.Row>
            ) : undefined
          }
        />
      </Flex>
    </Card>
  );
}

function IssuesCard({
  issues,
  filter,
  onFilter,
  compact,
}: {
  issues: ImportIssue[];
  filter: IssueFilter;
  onFilter: (value: IssueFilter) => void;
  compact: boolean;
}) {
  const errors = issues.filter((issue) => issue.severity === 'ERROR').length;
  const warnings = issues.filter((issue) => issue.severity === 'WARNING').length;
  // Одинаковые замечания возможны: ключ строки — порядковый номер.
  const visible = issues
    .map((issue, index) => ({ ...issue, key: index }))
    .filter((issue) => filter === 'all' || issue.severity === filter);

  const severity = (value: ImportIssue['severity']) => (
    <Tag color={SEVERITY_VIEW[value]?.color}>{SEVERITY_VIEW[value]?.label ?? value}</Tag>
  );
  const place = (issue: ImportIssue) =>
    [issue.sheet, issue.row === null ? null : `строка ${issue.row}`, issue.column].filter(Boolean).join(', ') ||
    '—';

  // Книга загрузки бывает из нескольких листов (у лимитов это «Лимиты» и «Лимиты ГГЭ»), и
  // «строка 3» без названия листа — не место, а загадка. Колонка появляется только там, где
  // лист вообще известен.
  const knowsSheet = issues.some((issue) => issue.sheet !== null);
  const sheetColumn: TableColumnsType<KeyedIssue> = knowsSheet
    ? [
        {
          title: 'Лист',
          dataIndex: 'sheet',
          width: 180,
          render: (value: string | null) => value ?? '—',
        },
      ]
    : [];

  const columns: TableColumnsType<KeyedIssue> = compact
    ? [
        {
          title: 'Замечание',
          key: 'issue',
          render: (_: unknown, issue) => (
            <Flex vertical gap={2}>
              <Flex gap={4} wrap align="center">
                {severity(issue.severity)}
                <Typography.Text type="secondary">{place(issue)}</Typography.Text>
              </Flex>
              <span>{humanMessage(issue.message)}</span>
              {issueExplanation(issue.code) && (
                <Typography.Text type="secondary">{issueExplanation(issue.code)}</Typography.Text>
              )}
              {issue.value !== null && (
                <Typography.Text type="secondary" style={{ wordBreak: 'break-all' }}>
                  Значение: {issue.value}
                </Typography.Text>
              )}
            </Flex>
          ),
        },
      ]
    : [
        { title: 'Уровень', dataIndex: 'severity', width: 150, render: severity },
        ...sheetColumn,
        { title: 'Строка', dataIndex: 'row', width: 90, render: (value: number | null) => value ?? '—' },
        { title: 'Колонка', dataIndex: 'column', width: 180, render: (value: string | null) => value ?? '—' },
        {
          title: 'Значение',
          dataIndex: 'value',
          width: 200,
          render: (value: string | null) =>
            value === null ? '—' : <span style={{ wordBreak: 'break-all' }}>{value}</span>,
        },
        {
          title: 'Сообщение',
          dataIndex: 'message',
          render: (message: string, issue) => (
            <Flex vertical gap={2}>
              <span>{humanMessage(message)}</span>
              {issueExplanation(issue.code) && (
                <Typography.Text type="secondary">{issueExplanation(issue.code)}</Typography.Text>
              )}
            </Flex>
          ),
        },
      ];

  return (
    <Card size="small" title="Замечания проверки">
      <Flex vertical gap="small">
        <Segmented<IssueFilter>
          value={filter}
          onChange={onFilter}
          options={[
            { value: 'all', label: `Все (${issues.length})` },
            { value: 'ERROR', label: `Ошибки (${errors})` },
            { value: 'WARNING', label: `Предупреждения (${warnings})` },
          ]}
        />
        <Table<KeyedIssue>
          rowKey="key"
          size="small"
          columns={columns}
          dataSource={visible}
          scroll={compact ? undefined : { x: knowsSheet ? 1000 : 820 }}
          locale={{ emptyText: 'Замечаний нет' }}
          pagination={{ pageSize: ISSUES_PAGE_SIZE, showSizeChanger: false, hideOnSinglePage: true }}
        />
      </Flex>
    </Card>
  );
}
