import {
  Alert,
  App,
  Button,
  Card,
  Flex,
  Grid,
  InputNumber,
  Select,
  Table,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import type { TableColumnsType } from 'antd';
import { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router';

import {
  ADMIN_IMPORTS_PAGE_SIZE,
  downloadImportFile,
  getImportCatalog,
  listImports,
  type ImportListQuery,
} from '../../../api/adminImports';
import { ApiError } from '../../../api/client';
import type { ImportDetails, ImportHistoryItem, ImportStatus } from '../../../api/types';
import { importDetailsPath } from '../../../app/returnPath';
import { accessOutcome, useAccessError } from '../../../auth/useAccessError';
import { useApiResource } from '../../../hooks/useApiResource';
import { saveDownloadedFile } from '../../../utils/download';
import { NoAccessPage } from '../../NoAccessPage';
import {
  IMPORT_MESSAGES,
  IMPORT_STATUSES,
  activationBlockText,
  activationErrorMessage,
  importErrorMessage,
  rollbackBlockText,
  rollbackErrorMessage,
  statusView,
} from './importMessages';
import { ImportUploadForm } from './ImportUploadForm';
import { IssuesButton } from './ImportIssues';
import { DATE_FORMAT, datasetTitle, periodList, periodText, StatusTag } from './importView';
import { ActivateDialog } from './ActivateDialog';
import { ActualizeDialog } from './ActualizeDialog';
import { CancelDialog } from './CancelDialog';
import { RollbackDialog } from './RollbackDialog';

/**
 * Статусы, у которых в истории есть строка версии: их данные уже применялись, поэтому версию
 * можно сделать активной снова. Разрешает активацию всё равно backend (`can_activate`).
 */
const ACTIVATABLE_STATUSES: ReadonlySet<ImportStatus> = new Set<ImportStatus>([
  'APPLIED',
  'SUPERSEDED',
  'ROLLED_BACK',
]);

/**
 * Загрузка данных: форма проверки файла и история загрузок. Загрузка не применяет данные —
 * после проверки открывается карточка загрузки с предпросмотром и отдельным применением.
 */
export function AdminImportsPage() {
  const { message } = App.useApp();
  const navigate = useNavigate();
  const screens = Grid.useBreakpoint();
  const compact = !screens.md;

  const catalogResource = useApiResource('catalog', getImportCatalog);
  const [accessError, setAccessError] = useState<ApiError | null>(null);

  const [offset, setOffset] = useState(0);
  const [datasetType, setDatasetType] = useState<string | null>(null);
  const [status, setStatus] = useState<ImportStatus | null>(null);
  const [year, setYear] = useState<number | null>(null);
  const query = useMemo<ImportListQuery>(
    () => ({ limit: ADMIN_IMPORTS_PAGE_SIZE, offset, datasetType, status, year }),
    [offset, datasetType, status, year],
  );
  const history = useApiResource(JSON.stringify(query), (signal) => listImports(query, signal));
  const [actualizeOpen, setActualizeOpen] = useState(false);
  const [rollbackId, setRollbackId] = useState<number | null>(null);
  const [activateId, setActivateId] = useState<number | null>(null);
  const [cancelId, setCancelId] = useState<number | null>(null);
  const [downloadingId, setDownloadingId] = useState<number | null>(null);

  const access = useAccessError(accessError ?? catalogResource.error ?? history.error);
  if (access === 'forbidden') {
    return <NoAccessPage />;
  }

  const catalog = catalogResource.data;

  function uploaded(details: ImportDetails) {
    if (details.status === 'VALIDATION_FAILED') {
      message.warning(IMPORT_MESSAGES.uploadedWithErrors);
    } else {
      message.success(IMPORT_MESSAGES.uploaded);
    }
    navigate(importDetailsPath(details.batch_id));
  }

  function fileView(item: ImportHistoryItem) {
    return (
      <Link to={importDetailsPath(item.batch_id)} style={{ wordBreak: 'break-all' }}>
        {item.original_filename ?? `Загрузка № ${item.batch_id}`}
      </Link>
    );
  }

  /**
   * «Откатить» — только у применённых загрузок. Если откат запрещён (не последняя версия,
   * закрытый период, историческая загрузка), кнопка неактивна, а причина — в подсказке.
   */
  function rollbackView(item: ImportHistoryItem) {
    if (item.status !== 'APPLIED') {
      return null;
    }
    const button = (
      <Button
        size="small"
        danger
        disabled={!item.can_rollback}
        onClick={() => setRollbackId(item.batch_id)}
      >
        Откатить
      </Button>
    );
    const blocked = item.can_rollback ? null : rollbackBlockText(item.rollback_block_reason);
    return blocked ? (
      <Tooltip title={blocked}>
        <span aria-label={`Откат недоступен: ${blocked}`}>{button}</span>
      </Tooltip>
    ) : (
      button
    );
  }

  /**
   * «Сделать активной» — у версии, которая уже применялась (в том числе откаченной). Активация
   * не загружает файл заново: переключаются указатели активных версий (2.5B).
   */
  function activateView(item: ImportHistoryItem) {
    if (!ACTIVATABLE_STATUSES.has(item.status)) {
      return null;
    }
    // Версия может быть активна во всём своём scope, в его части или нигде (2.5C): состояние
    // называется словами, а точный список месяцев — в подсказке.
    const activeIn = item.active_periods.length;
    const scope = item.scope_periods.length;
    if (item.is_fully_active) {
      return (
        <Tooltip title={`Активна в периодах: ${periodList(item.active_periods)}`}>
          <Tag color="success">Активна</Tag>
        </Tooltip>
      );
    }
    // Закрытый месяц — единственный запрет, который администратор может снять сам, поэтому
    // окно остаётся открываемым: в нём названы месяцы, которые нужно переоткрыть. Подтверждение
    // в таком окне всё равно недоступно. Остальные запреты окно ничем не дополнит.
    const reopenable = item.activation_block_reason === 'PERIOD_CLOSED';
    const button = (
      <Button
        size="small"
        aria-label={`Сделать активной загрузку № ${item.batch_id}`}
        disabled={!item.can_activate && !reopenable}
        onClick={() => setActivateId(item.batch_id)}
      >
        Сделать активной
      </Button>
    );
    const blocked = item.can_activate ? null : activationBlockText(item.activation_block_reason);
    const action = blocked ? (
      <Tooltip title={blocked}>
        <span aria-label={`Активация недоступна: ${blocked}`}>{button}</span>
      </Tooltip>
    ) : (
      button
    );
    if (activeIn === 0) {
      return action;
    }
    return (
      <Flex gap={4} wrap align="center">
        <Tooltip title={`Активна в периодах: ${periodList(item.active_periods)}`}>
          <Tag color="processing" aria-label={`Частично активна: ${activeIn} из ${scope}`}>
            Частично активна · {activeIn} из {scope}
          </Tag>
        </Tooltip>
        {action}
      </Flex>
    );
  }

  /** «Отменить загрузку» — только у непринятых: применённые версии остаются в истории. */
  function cancelView(item: ImportHistoryItem) {
    if (!item.can_cancel) {
      return null;
    }
    return (
      <Button
        size="small"
        aria-label={`Отменить загрузку № ${item.batch_id}`}
        onClick={() => setCancelId(item.batch_id)}
      >
        Отменить загрузку
      </Button>
    );
  }

  function actionsView(item: ImportHistoryItem) {
    return (
      <Flex gap={4} wrap>
        {item.source_system === 'EXCEL' && item.original_filename && (
          <Button
            size="small"
            aria-label={`Скачать Excel загрузки № ${item.batch_id}`}
            disabled={item.file_deleted || downloadingId !== null}
            loading={downloadingId === item.batch_id}
            onClick={() => void download(item)}
          >
            Скачать Excel
          </Button>
        )}
        {activateView(item)}
        {rollbackView(item)}
        {cancelView(item)}
      </Flex>
    );
  }

  async function download(item: ImportHistoryItem) {
    setDownloadingId(item.batch_id);
    try {
      const file = await downloadImportFile(item.batch_id);
      saveDownloadedFile(file, item.original_filename ?? `import-${item.batch_id}.xlsx`);
    } catch (reason) {
      const error = reason instanceof ApiError ? reason : new ApiError('network');
      if (accessOutcome(error)) {
        setAccessError(error);
      } else {
        message.error(importErrorMessage(error));
      }
    } finally {
      setDownloadingId(null);
    }
  }

  function issuesView(item: ImportHistoryItem) {
    return (
      <IssuesButton
        batchId={item.batch_id}
        errors={item.counts.errors}
        warnings={item.counts.warnings}
      />
    );
  }

  function uploadedView(item: ImportHistoryItem) {
    return (
      <Flex vertical>
        <span>{DATE_FORMAT.format(new Date(item.created_at))}</span>
        <Typography.Text type="secondary" style={{ wordBreak: 'break-all' }}>
          {item.created_by ?? 'без пользователя (CLI)'}
        </Typography.Text>
      </Flex>
    );
  }

  const columns: TableColumnsType<ImportHistoryItem> = [
    { title: '№', dataIndex: 'batch_id', width: 72 },
    { title: 'Файл', key: 'file', render: (_: unknown, item) => fileView(item) },
    {
      title: 'Тип данных',
      dataIndex: 'dataset_type',
      render: (value: string) => datasetTitle(catalog, value),
    },
    {
      title: 'Период',
      key: 'period',
      render: (_: unknown, item) => periodText(item.period_from, item.period_to),
    },
    { title: 'Статус', dataIndex: 'status', render: (value: string) => <StatusTag status={value} /> },
    {
      title: 'Строк',
      key: 'rows',
      responsive: ['lg'],
      render: (_: unknown, item) => `${item.counts.accepted_rows} из ${item.counts.source_rows}`,
    },
    { title: 'Замечания', key: 'issues', render: (_: unknown, item) => issuesView(item) },
    { title: 'Загружено', key: 'uploaded', responsive: ['lg'], render: (_: unknown, item) => uploadedView(item) },
    // Закреплена справа: при горизонтальной прокрутке таблицы действие не уходит за край.
    {
      title: 'Действие',
      key: 'actions',
      fixed: 'right',
      width: 220,
      render: (_: unknown, item) => actionsView(item),
    },
  ];

  const compactColumns: TableColumnsType<ImportHistoryItem> = [
    {
      title: 'Загрузка',
      key: 'import',
      render: (_: unknown, item) => (
        <Flex vertical gap={4}>
          <Flex gap={6} wrap align="center">
            <Typography.Text type="secondary">№ {item.batch_id}</Typography.Text>
            {fileView(item)}
          </Flex>
          <span>
            {datasetTitle(catalog, item.dataset_type)} · {periodText(item.period_from, item.period_to)}
          </span>
          <Flex gap={4} wrap>
            <StatusTag status={item.status} />
            {issuesView(item)}
          </Flex>
          {uploadedView(item)}
          {actionsView(item)}
        </Flex>
      ),
    },
  ];

  const filtered = datasetType !== null || status !== null || year !== null;

  return (
    <Flex vertical gap="middle">
      <Card size="small">
        <Flex wrap align="center" justify="space-between" gap="small">
          <Flex vertical>
            <Typography.Title level={5} style={{ margin: 0 }}>
              Актуализировать данные
            </Typography.Title>
            <Typography.Text type="secondary">
              Загрузить файл и заменить данные только за выбранные месяцы — остальные останутся
              на прежних версиях.
            </Typography.Text>
          </Flex>
          <Button
            type="primary"
            size="large"
            disabled={!catalog}
            onClick={() => setActualizeOpen(true)}
          >
            Актуализировать данные
          </Button>
        </Flex>
      </Card>

      <Card title="Проверка файла" size="small">
        {catalogResource.error && !access ? (
          <Alert
            type="error"
            showIcon
            title="Не удалось загрузить типы данных"
            description={importErrorMessage(catalogResource.error)}
            action={
              <Button size="small" onClick={catalogResource.reload}>
                Повторить
              </Button>
            }
          />
        ) : catalog ? (
          <ImportUploadForm catalog={catalog} onUploaded={uploaded} onAccessError={setAccessError} />
        ) : (
          <Typography.Text type="secondary">Загрузка типов данных…</Typography.Text>
        )}
      </Card>

      <Card title="История загрузок" size="small">
        <Flex vertical gap="small">
          <Flex wrap gap="small">
            <Select<string>
              aria-label="Фильтр по типу данных"
              allowClear
              placeholder="Все типы данных"
              value={datasetType ?? undefined}
              style={{ width: 240, maxWidth: '100%' }}
              options={(catalog?.datasets ?? []).map((item) => ({
                value: item.dataset_type,
                label: item.title,
              }))}
              onChange={(value) => {
                setOffset(0);
                setDatasetType(value ?? null);
              }}
            />
            <Select<ImportStatus>
              aria-label="Фильтр по статусу"
              allowClear
              placeholder="Все статусы"
              value={status ?? undefined}
              style={{ width: 220, maxWidth: '100%' }}
              options={IMPORT_STATUSES.map((value) => ({ value, label: statusView(value).label }))}
              onChange={(value) => {
                setOffset(0);
                setStatus(value ?? null);
              }}
            />
            <InputNumber<number>
              aria-label="Фильтр по году"
              placeholder="Год"
              min={2000}
              max={2100}
              precision={0}
              value={year}
              style={{ width: 110 }}
              onChange={(value) => {
                setOffset(0);
                setYear(typeof value === 'number' ? value : null);
              }}
            />
          </Flex>
          {history.error && !access ? (
            <Alert
              type="error"
              showIcon
              title="Не удалось загрузить историю"
              description={importErrorMessage(history.error)}
              action={
                <Button size="small" onClick={history.reload}>
                  Повторить
                </Button>
              }
            />
          ) : (
            <Table<ImportHistoryItem>
              rowKey="batch_id"
              size="middle"
              columns={compact ? compactColumns : columns}
              dataSource={history.data?.items ?? []}
              loading={history.loading}
              scroll={compact ? undefined : { x: 900 }}
              locale={{ emptyText: filtered ? 'Загрузки не найдены' : 'Загрузок пока нет' }}
              pagination={{
                current: Math.floor(offset / ADMIN_IMPORTS_PAGE_SIZE) + 1,
                pageSize: ADMIN_IMPORTS_PAGE_SIZE,
                total: history.data?.total ?? 0,
                showSizeChanger: false,
                hideOnSinglePage: true,
                onChange: (page) => setOffset((page - 1) * ADMIN_IMPORTS_PAGE_SIZE),
              }}
            />
          )}
        </Flex>
      </Card>

      <RollbackDialog
        batchId={rollbackId}
        catalog={catalog}
        onClose={() => setRollbackId(null)}
        onRolledBack={() => {
          setRollbackId(null);
          message.success(IMPORT_MESSAGES.rolledBack);
          // Статусы меняются у двух строк: откаченной и восстановленной загрузки.
          history.reload();
        }}
        onFailed={(error) => {
          setRollbackId(null);
          if (accessOutcome(error)) {
            setAccessError(error);
            return;
          }
          message.error(rollbackErrorMessage(error));
          history.reload();
        }}
      />
      {catalog && (
        <ActualizeDialog
          open={actualizeOpen}
          catalog={catalog}
          onClose={() => setActualizeOpen(false)}
          onDone={(details) => {
            setActualizeOpen(false);
            message.success(IMPORT_MESSAGES.actualized);
            history.reload();
            navigate(importDetailsPath(details.batch_id));
          }}
          onAccessError={setAccessError}
        />
      )}
      <ActivateDialog
        batchId={activateId}
        catalog={catalog}
        onClose={() => setActivateId(null)}
        onActivated={(result) => {
          setActivateId(null);
          message.success(
            result.changed ? IMPORT_MESSAGES.activated : IMPORT_MESSAGES.alreadyActive,
          );
          // Меняются статусы двух строк: активированной и вытесненной версии.
          history.reload();
        }}
        onFailed={(error) => {
          setActivateId(null);
          if (accessOutcome(error)) {
            setAccessError(error);
            return;
          }
          message.error(activationErrorMessage(error));
          history.reload();
        }}
      />
      <CancelDialog
        batchId={cancelId}
        onClose={() => setCancelId(null)}
        onCancelled={(result) => {
          setCancelId(null);
          message.success(
            result.changed ? IMPORT_MESSAGES.cancelled : IMPORT_MESSAGES.cancelAlready,
          );
          history.reload();
        }}
        onFailed={(error) => {
          setCancelId(null);
          if (accessOutcome(error)) {
            setAccessError(error);
            return;
          }
          message.error(importErrorMessage(error));
          history.reload();
        }}
      />
    </Flex>
  );
}
